"""Tests for planning, recovery, handoff and stop behaviour of the task loop."""
import json
import tempfile
import threading
import unittest
from dataclasses import replace
from pathlib import Path
from unittest.mock import patch

from jarvis.agent.loop import Agent
from jarvis.agent.observation import Observation, observe
from jarvis.agent.planner import InvalidPlan, Step, parse_plan
from jarvis.agent.stop import Stop
from jarvis.agent.task import TaskRunner
from jarvis.models.types import Call, Reply
from jarvis.storage.store import Store
from jarvis.tools.registry import build


def plan_reply(*goals):
    return Reply(json.dumps([{"goal": g, "expect": "done"} for g in goals]), [])


class ScriptedModel:
    """Return queued replies, recording whether each call was a planning call."""

    def __init__(self, replies):
        self.replies = list(replies)
        self.calls = 0

    def complete(self, messages, tools):
        self.calls += 1
        return self.replies.pop(0)


class TaskLoopTests(unittest.TestCase):
    def setUp(self):
        patcher = patch.multiple("jarvis.agent.task", LATE_NAG_SECONDS=0, SETTLE_SECONDS=0)
        patcher.start()
        self.addCleanup(patcher.stop)
        waiting = patch("jarvis.agent.live_check.WAIT_SECONDS", 0)  # the simulated desktop never changes by itself
        waiting.start()
        self.addCleanup(waiting.stop)
        # These tests script every model reply, so command interpretation must not consume one.
        router = patch("jarvis.agent.loop.route_command", return_value=None)
        router.start()
        self.addCleanup(router.stop)
        self.temp = tempfile.TemporaryDirectory()
        self.root = Path(self.temp.name)
        self.windows = [{"title": "Desktop", "handle": 1}]
        self.tools = build(self.root)
        self.tools["open_item"] = replace(
            self.tools["open_item"], function=lambda name="": {"error": "No selection in the simulated desktop"})
        self.tools["show_numbers"] = replace(
            self.tools["show_numbers"], function=lambda: {"say": "Numbered the simulated controls."})
        self.tools["list_windows"] = replace(self.tools["list_windows"], function=lambda: list(self.windows))
        self.tools["active_window"] = replace(
            self.tools["active_window"], function=lambda: {"handle": 1, "title": "Desktop"})
        self.tools["inspect_window"] = replace(
            self.tools["inspect_window"], function=lambda handle, query="": {"handle": handle, "controls": []})

    def tearDown(self):
        self.temp.cleanup()

    def agent(self, replies, stop=None):
        agent = Agent(ScriptedModel(replies), self.tools, Store(self.root / "data"),
                      stop or Stop(), lambda *_: True, planning=True)
        return agent

    def test_parse_plan_accepts_strings_and_objects(self):
        steps = parse_plan('Plan: ["open notepad", {"goal": "type hi", "expect": "text shown"}]')
        self.assertEqual(steps, [Step("open notepad"), Step("type hi", "text shown")])

    def test_parse_plan_rejects_garbage(self):
        self.assertEqual(parse_plan("no json here"), [])

    def test_nested_dependencies_are_scoped_and_bounded(self):
        steps = parse_plan('[{"goal":"send","after":[2]}, {"goal":"draft","steps":'
                           '[{"goal":"review","after":[2]},"write"]}]')
        self.assertEqual([s.goal for s in steps], ["write", "review", "send"])
        self.assertEqual(steps[0].groups, ("draft",))
        for bad in ('[{"goal":"phase","steps":[]}]',
                    '[{"goal":"group","steps":[{"goal":"loop","after":[1]}]}]',
                    '[{"goal":"group","steps":["a","b","c","d","e","f"]},"g"]'):
            with self.assertRaises(InvalidPlan):
                parse_plan(bad)
        self.assertEqual(parse_plan("[1, null, {}]"), [])

    def test_dependencies_preserve_order_when_ready(self):
        plan = parse_plan('[{"goal":"review","after":[2]}, "prepare", "report"]')
        self.assertEqual([s.goal for s in plan], ["prepare", "review", "report"])
        for bad in ('[{"goal":"a","after":[1]}]', '[{"goal":"a","after":[2]}]',
                    '[{"goal":"a","after":[true]}]', '["a", null]', json.dumps(["a"] * 7)):
            with self.assertRaises(InvalidPlan):
                parse_plan(bad)

    def test_preview_does_not_run_actions(self):
        agent = self.agent([])
        with patch.object(agent, "execute") as execute:
            answer = agent.run("plan only list the files then save a note")
        self.assertIn("2.", answer)
        execute.assert_not_called()

    def test_steps_run_in_order_and_complete(self):
        write = Reply("", [Call("1", "write_file", {"path": "note.txt", "text": "t"})])
        agent = self.agent([Reply("first done", []), write, Reply("second done", [])])
        agent.last_window = None
        answer = agent.run("list the files then save a note")
        self.assertIn("first done", answer)
        self.assertIn("second done", answer)

    def test_failed_step_is_retried_then_replanned(self):
        failing = Reply("", [Call("1", "read_file", {"path": "missing"})])
        replies = [plan_reply("select the missing file"),
                   failing, Reply("Unable", []), Reply("Unable", []), Reply("Unable", []),
                   failing, Reply("Unable", []), Reply("Unable", []), Reply("Unable", []),
                   plan_reply("check the other folder"),
                   Reply("recovered", [])]
        agent = self.agent(replies)
        answer = agent.run("select the missing file")
        self.assertIn("recovered", answer)

    def test_unusable_plan_falls_back_to_the_request(self):
        write = Reply("", [Call("1", "write_file", {"path": "note.txt", "text": "t"})])
        agent = self.agent([Reply("not a plan", []), write, Reply("handled directly", [])])
        self.assertIn("handled directly", agent.run("save the report"))

    def test_protected_desktop_stops_with_manual_handoff(self):
        def blocked():
            raise RuntimeError("Windows is showing a protected desktop or locked session.")
        self.tools["active_window"] = replace(self.tools["active_window"], function=blocked)
        agent = self.agent([plan_reply("select the report")])
        self.assertTrue(agent.run("select the report").startswith("Manual action needed"))

    def test_stop_during_planning_raises(self):
        stop = Stop()
        agent = self.agent([plan_reply("select the report")], stop)
        stop.event.set()
        with self.assertRaises(InterruptedError):
            agent.run("select the report")

    def test_stop_between_steps_raises(self):
        stop = Stop()
        model = ScriptedModel([plan_reply("list the files", "list the files again"), Reply("one", [])])
        original = model.complete

        def complete(messages, tools):
            reply = original(messages, tools)
            if model.calls == 2:
                stop.event.set()
            return reply

        model.complete = complete
        agent = Agent(model, self.tools, Store(self.root / "data"), stop, lambda *_: True, planning=True)
        with self.assertRaises(InterruptedError):
            agent.run("list the files then open it")

    def test_pause_blocks_until_resumed(self):
        stop = Stop()
        stop.paused.set()
        finished = threading.Event()
        threading.Thread(target=lambda: (stop.check(), finished.set()), daemon=True).start()
        self.assertFalse(finished.wait(0.2))
        stop.paused.clear()
        self.assertTrue(finished.wait(1))

    def test_new_windows_are_reported(self):
        before = Observation("Desktop", 1, {1: "Desktop"})
        after = Observation("Save As", 2, {1: "Desktop", 2: "Save As"})
        self.assertEqual(after.appeared_since(before), ["Save As"])

    def test_focus_change_is_reported(self):
        observation = Observation("Netflix - Google Chrome", 9, {9: "Netflix - Google Chrome"})
        self.assertIn("Netflix", observation.focus_note(5))
        self.assertIsNone(observation.focus_note(9))
        self.assertIsNone(observation.focus_note(None))

    def show_screens(self, screens, buttons=("Close",)):
        """Show ``screens``, each offering ``buttons``, until one of those buttons is invoked inside a screen."""
        state = {"screens": list(screens), "presses": []}

        def inspect(handle, query="", within=""):
            if within:
                return {"handle": handle, "controls": [{"name": b, "type": "Button"} for b in buttons]}
            return {"handle": handle, "controls": [{"name": name, "type": "Pane"} for name in state["screens"]]}

        def press(handle, name, action, text="", within=""):
            state["presses"].append((name, within))
            state["screens"].remove(within)
            return {"performed": action}

        self.tools["inspect_window"] = replace(self.tools["inspect_window"], function=inspect)
        self.tools["control_action"] = replace(self.tools["control_action"], function=press)
        return state

    def run_task(self, approve=None):
        write = Reply("", [Call("1", "write_file", {"path": "note.txt", "text": "t"})])
        agent = self.agent([Reply("done", []), write, Reply("done", [])])
        if approve:
            agent.approve = approve
        return agent.run("list the files then save a note")

    def test_activation_wizard_is_closed_with_its_close_button(self):
        state = self.show_screens(["Microsoft Office Activation Wizard"])
        answer = self.run_task()
        self.assertIn("list the files -> done", answer)
        self.assertEqual(state["presses"], [("Close", "Microsoft Office Activation Wizard")])
        self.assertEqual(state["screens"], [])

    def test_next_safe_button_is_tried_when_close_is_missing(self):
        state = self.show_screens(["Welcome to the app"], buttons=("Not now",))
        self.run_task()
        self.assertEqual([name for name, _ in state["presses"]], ["Not now"])
        self.assertEqual(state["screens"], [])

    def test_declined_approval_stops_after_one_attempt(self):
        state = self.show_screens(["Microsoft Office Activation Wizard"])
        answer = self.run_task(approve=lambda name, _: name != "control_action")
        self.assertFalse(answer.startswith("Manual action needed"))
        self.assertEqual(state["presses"], [])

    def test_sign_in_screen_without_a_safe_button_requires_handoff(self):
        state = self.show_screens(["Sign in to your account"], buttons=())
        answer = self.run_task()
        self.assertTrue(answer.startswith("Manual action needed"))
        self.assertIn("Sign in", answer)
        self.assertEqual(state["presses"], [])

    def start_screen(self, title="Word (Product Activation Failed)", items=("Blank document",)):
        presses, shown = [], list(items)

        def press(handle, name, action, text="", within=""):
            presses.append(name)
            shown.remove(name)  # choosing the item replaces the start screen
            return {"performed": action}

        self.tools["active_window"] = replace(self.tools["active_window"],
                                              function=lambda: {"handle": 1, "title": title})
        self.tools["inspect_window"] = replace(
            self.tools["inspect_window"],
            function=lambda handle, query="": {"handle": handle, "controls": [
                {"name": name, "type": "Hyperlink"} for name in shown]})
        self.tools["control_action"] = replace(self.tools["control_action"], function=press)
        return presses

    def test_start_screen_opens_a_blank_file_when_later_steps_type_into_it(self):
        presses = self.start_screen()
        write = Reply("", [Call("1", "write_file", {"path": "note.txt", "text": "t"})])
        agent = self.agent([Reply("typed", []), write, Reply("saved", [])])
        agent.run("list the files then save a note")
        self.assertEqual(presses, ["Blank document"])
        self.assertEqual(agent.last_window, 1)

    def test_blank_file_is_wanted_only_when_no_existing_file_is_opened(self):
        wanted = TaskRunner._edits_a_new_file
        self.assertTrue(wanted([Step("type hello"), Step("save it as a.docx")]))
        self.assertFalse(wanted([Step("open the report"), Step("type hello")]))
        self.assertFalse(wanted([Step("select the first file")]))
        self.assertFalse(wanted([]))

    def test_window_that_already_holds_a_document_is_left_alone(self):
        presses = self.start_screen(title="Document1 - Word")
        write = Reply("", [Call("1", "write_file", {"path": "note.txt", "text": "t"})])
        self.agent([Reply("listed", []), write, Reply("saved", [])]).run("list the files then save a note")
        self.assertEqual(presses, [])

    def test_modal_dialog_owned_by_a_window_is_a_blocking_screen(self):
        self.windows.append({"title": "Microsoft Office Activation Wizard", "handle": 7, "owner": 1})
        observation, _ = observe(self.agent([]))
        self.assertEqual(observation.blocking[0].name, "Microsoft Office Activation Wizard")
        self.assertEqual(observation.blocking[0].handle, 7)

    def test_ordinary_dialog_is_reported_and_left_open(self):
        state = self.show_screens(["Save As"])
        observation, _ = observe(self.agent([]))
        self.assertEqual([s.name for s in observation.blocking], ["Save As"])
        self.assertIsNone(observation.handoff_screen())
        self.run_task()
        self.assertEqual(state["presses"], [])


if __name__ == "__main__":
    unittest.main()
