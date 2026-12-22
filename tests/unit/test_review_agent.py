"""Regression tests for routing, permission and context-size faults in the agent."""
import json
import unittest
from types import SimpleNamespace
from unittest.mock import MagicMock, patch

from jarvis.agent import context_budget, loop
from jarvis.agent.commands import app_target, match_command, match_front_command, window_title_request
from jarvis.agent.desktop_plan import select_search_controls
from jarvis.agent.home_commands import match_home
from jarvis.agent.intents import split_actions
from jarvis.agent.permissions import PermissionPolicy
from jarvis.agent.task import TaskRunner
from jarvis.models.types import Call, Reply
from jarvis.tools.base import Tool


def agent_with(tools=None):
    return loop.Agent(MagicMock(), tools or {}, MagicMock(), MagicMock(), MagicMock(return_value=False))


def key_of(text):
    call = match_front_command(text, 0)
    return call.arguments.get("key") if call and call.name == "press_key" else None


class Routing(unittest.TestCase):
    def test_everyday_key_phrases(self):
        for text, key in (("switch windows", "alt+tab"), ("switch tab", "ctrl+tab"), ("hit enter", "enter"),
                          ("switch to the next tab", "ctrl+tab"), ("go to the previous tab", "ctrl+shift+tab")):
            self.assertEqual(key_of(text), key, text)
        self.assertIsNone(window_title_request("switch to the next tab"))
        self.assertIsNone(app_target("go to the next tab"))

    def test_new_tab_is_not_an_application(self):
        for text in ("open a new tab", "open new window"):
            self.assertIsNone(match_command(text), text)
        self.assertEqual(match_command("open the calculator").arguments, {"app": "calculator"})

    def test_volume_and_brightness_words(self):
        for text, arguments in (("increase the volume", {"key": "volumeup"}),
                                ("turn down the volume", {"key": "volumedown"}),
                                ("turn down the brightness", {"action": "down"}),
                                ("increase brightness", {"action": "up"})):
            self.assertEqual(match_command(text).arguments, arguments, text)

    def test_general_questions_are_not_system_info(self):
        for text in ("what is memory", "explain how memory works", "how do I free up disk space"):
            self.assertIsNone(match_command(text), text)
        self.assertEqual(match_command("how much disk space is free").name, "system_info")

    def test_screen_things_are_not_house_devices(self):
        for text in ("turn it off", "toggle the word wrap checkbox", "turn off notifications"):
            self.assertIsNone(match_home(text), text)
        self.assertEqual(match_home("turn on the lights").name, "home_turn")

    def test_copy_and_paste_runs_without_the_model(self):
        self.assertEqual(split_actions("select all and copy"), ["select all", "copy"])
        agent = agent_with()
        with patch.object(agent, "_run_steps", return_value="done") as steps:
            self.assertEqual(agent.run("select all and copy"), "done")
        steps.assert_called_once_with("select all and copy", ["select all", "copy"])


class Refusals(unittest.TestCase):
    def test_a_declined_step_is_not_tried_again(self):
        agent = MagicMock()
        agent._run_single.return_value = "Stopped because an action was declined."
        agent.live.rescue.side_effect = lambda goal, reported, seen=None: reported
        runner = TaskRunner(agent)
        with patch.object(runner, "_inspect", return_value=(None, None, [])):
            runner.run("save it", [SimpleNamespace(goal="save it", expect="")])
        self.assertEqual(agent._run_single.call_count, 1)

    def test_a_declined_action_is_not_escalated(self):
        agent = agent_with()
        agent.escalation = MagicMock()
        with patch.object(agent, "_run_model_loop", return_value="Stopped because an action was declined."):
            agent._run_with_escalation("delete the file")
        agent.approve.assert_not_called()

    def test_a_broken_local_reply_can_be_escalated(self):
        agent = agent_with()
        agent.escalation = MagicMock()
        with patch.object(agent, "_run_model_loop", side_effect=RuntimeError("invalid JSON")):
            self.assertIn("invalid JSON", agent._run_with_escalation("open the file"))
        agent.approve.assert_called_once()

    def test_never_touch_covers_a_window_named_by_handle(self):
        tool = Tool("press", MagicMock(return_value={}), {"handle": "integer"})
        agent = agent_with({"press_key": tool})
        policy = PermissionPolicy.__new__(PermissionPolicy)
        policy.tier, policy.denied_apps, policy.disabled = "normal", ["bank"], []
        agent.extras = SimpleNamespace(policy=policy)
        with patch.object(loop, "_foreground_title", return_value="Notepad"), \
                patch.object(loop, "_window_title", return_value="My Bank"):
            result = agent.execute(Call("x", "press_key", {"handle": 5}))
        self.assertIn("Blocked", result["error"])
        tool.function.assert_not_called()


def schema(name):
    return {"name": name, "description": "x " * 150, "parameters": {}}


class ContextSize(unittest.TestCase):
    local = SimpleNamespace(settings=SimpleNamespace(provider="llama"))

    def test_a_long_page_and_many_tools_fit_the_local_window(self):
        schemas = [schema(f"tool_{n}") for n in range(180)] + [schema("page_read"), schema("list_windows")]
        messages = [{"role": "system", "content": "rules"}, {"role": "user", "content": "old " * 4000},
                    {"role": "assistant", "content": "ok"}, {"role": "user", "content": "read the page"},
                    {"role": "assistant", "content": "", "tool_calls": [loop.encode_call(Call("1", "page_read", {}))]},
                    {"role": "tool", "tool_call_id": "1", "content": "word " * 20000}]
        fitted, chosen = context_budget.fit(self.local, messages, schemas)
        self.assertLess(context_budget.estimate(json.dumps([fitted, chosen])), 7000)
        self.assertLessEqual({"page_read", "list_windows"}, {s["name"] for s in chosen})
        self.assertEqual([m["role"] for m in fitted], ["system", "user", "assistant", "tool"])
        self.assertEqual(len(messages[-1]["content"]), 100000, "the stored history is left alone")

    def test_cloud_models_get_everything(self):
        cloud = SimpleNamespace(settings=SimpleNamespace(provider="openai"))
        messages, schemas = [{"role": "user", "content": "a" * 99999}], [schema("a")]
        self.assertEqual(context_budget.fit(cloud, messages, schemas), (messages, schemas))

    def test_tool_results_are_capped_when_stored(self):
        agent = agent_with({"read": Tool("read", lambda: {"text": "a" * 50000}, {})})
        agent._run_calls([Call("1", "read", {})], loop.TaskProgress([], set()))
        self.assertLessEqual(len(agent.messages[-1]["content"]), context_budget.MAX_STORED_CHARS)

    def test_a_partial_control_choice_is_rejected(self):
        agent = MagicMock()
        agent._complete.return_value = Reply("", [Call("1", "select_controls", {"field": "q"})])
        controls = [{"name": "q", "type": "Edit"}, {"name": "Go", "type": "Button"}]
        self.assertIsNone(select_search_controls(agent, "r", 1, "v", {"controls": controls}))


if __name__ == "__main__":
    unittest.main()
