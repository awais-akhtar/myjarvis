"""Tests for tool routing, approvals and bounded execution."""
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from jarvis.agent.loop import Agent
from jarvis.agent.stop import Stop
from jarvis.models.types import Call, Reply
from jarvis.storage.store import Store
from jarvis.tools.registry import build
from jarvis.tools.system import Workspace


class FakeModel:
    def __init__(self, replies):
        self.replies = iter(replies)

    def complete(self, messages, tools):
        return next(self.replies)


class AgentTests(unittest.TestCase):
    def setUp(self):
        router = patch("jarvis.agent.loop.route_command", return_value=None)  # replies are scripted per test
        router.start()
        self.addCleanup(router.stop)
        self.temp = tempfile.TemporaryDirectory()
        self.root = Path(self.temp.name)
        self.store = Store(self.root / "data")

    def tearDown(self):
        self.temp.cleanup()

    def test_case_survives_restart_without_executing_suggestions(self):
        model = FakeModel([Reply("Check the cable.", []), Reply("Try a different port.", [])])
        agent = Agent(model, {}, self.store, Stop(), lambda *_: False)
        self.assertEqual(agent.run("Help me solve why my monitor flickers"), "Check the cable.")
        other = Agent(model, {}, Store(self.root / "data"), Stop(), lambda *_: False)
        self.assertIn("different port", other.run("Case update, the cable is secure"))
        review = other.run("resume my case")
        for phrase in ("flickers", "the cable is secure", "different port"):
            self.assertIn(phrase, review)
        other.run("forget my case")
        self.assertIsNone(self.store.problem())

    def test_diagnosis_compares_real_values_without_model_calls(self):
        agent = Agent(FakeModel([]), {}, self.store, Stop(), lambda *_: False)
        samples = [{"cpu": 96, "ram": 91, "free": 3}, {"cpu": 24, "ram": 60, "free": 6}]
        with patch("jarvis.agent.problem.measure", side_effect=samples):
            self.assertIn("Task Manager", agent.run("diagnose my PC"))
            result = agent.run("check my PC again")
        self.assertIn("-72.0", result)
        self.assertIn("+3.00 GiB", result)

    def test_problem_advice_does_not_dispatch_model_tools(self):
        model = FakeModel([Reply("", [Call("1", "open_app", {"app": "Notepad"})])])
        agent = Agent(model, {}, self.store, Stop(), lambda *_: False)
        with patch.object(agent, "execute") as execute:
            self.assertIn("rethink", agent.run("help me solve a printing issue"))
            execute.assert_not_called()

    def test_case_repetition_prompts_a_different_question(self):
        repeated = Reply("Check the cable.", [])
        model = FakeModel([repeated, repeated, Reply("Does another screen flicker?", [])])
        agent = Agent(model, {}, self.store, Stop(), lambda *_: False)
        agent.run("help me solve why the monitor flickers")
        self.assertEqual(agent.run("that didn't work"), "Does another screen flicker?")

    def test_audio_diagnosis_handles_balance_already_checked(self):
        agent = Agent(FakeModel([]), {}, self.store, Stop(), lambda *_: False)
        self.assertIn("channel levels", agent.run("help me fix headphones playing in one ear on my laptop"))
        self.assertIn("second Windows app", agent.run("case update, balance is equal"))

    def test_conversation_remembers_follow_up_without_control_tools(self):
        agent = Agent(None, {}, self.store, Stop(), lambda *_: False, planning=True)
        with patch.object(agent, "_complete", side_effect=[Reply("Hello Sam", []), Reply("Sam", [])]) as model, \
                patch("jarvis.agent.loop.route_command") as route:
            agent.run("Hello Jarvis, my name is Sam.")
            self.assertEqual(agent.run("What name did I just tell you?"), "Sam")
        route.assert_not_called()
        self.assertEqual(model.call_args.kwargs["schemas"], [])
        self.assertEqual(model.call_args.args[0][-2]["content"], "Hello Sam")

    def test_denied_write_never_executes(self):
        model = FakeModel([Reply("", [Call("1", "write_file", {"path": "x", "text": "test"})]),
                           Reply("Declined", [])])
        agent = Agent(model, build(self.root), self.store, Stop(), lambda *_: False)
        self.assertIn("declined", agent.run("Write a file in the workspace"))
        self.assertFalse((self.root / "x").exists())
        self.assertIn("declined", agent.messages[-2]["content"])

    def test_approved_write_and_read(self):
        agent = Agent(FakeModel([]), build(self.root), self.store, Stop(), lambda *_: True)
        self.assertIn("written", agent.execute(Call("1", "write_file", {"path": "x", "text": "hello"})))
        self.assertEqual(agent.execute(Call("2", "read_file", {"path": "x"}))["text"], "hello")

    def test_workspace_escape_is_rejected(self):
        with self.assertRaises(ValueError):
            Workspace(self.root).read_file("../outside")

    def test_invalid_arguments_are_rejected(self):
        agent = Agent(FakeModel([]), build(self.root), self.store, Stop(), lambda *_: True)
        self.assertIn("error", agent.execute(Call("1", "volume", {"level": True})))
        self.assertIn("error", agent.execute(Call("2", "write_file", {"path": "x"})))

    def test_cancel_prevents_model_call(self):
        stop = Stop()
        stop.event.set()
        agent = Agent(FakeModel([]), build(self.root), self.store, stop, lambda *_: True)
        with self.assertRaises(InterruptedError):
            agent.run("Do something")

    def test_referential_action_receives_prior_request(self):
        agent = Agent(FakeModel([Reply("Need a target", [])] * 3), build(self.root),
                      self.store, Stop(), lambda *_: True)
        agent.messages.append({"role": "user", "content": "Create a summary in Word"})
        agent._run_single("Now save that as PDF")
        self.assertIn("Previous user request: Create a summary in Word", agent.messages[0]["content"])

    def test_saved_fact_reaches_next_model_request(self):
        self.store.remember("I prefer tea")
        agent = Agent(FakeModel([Reply("Tea noted", [])]), build(self.root),
                      self.store, Stop(), lambda *_: True)
        self.assertEqual(agent.run("Hello"), "Tea noted")
        self.assertIn("I prefer tea", agent.messages[0]["content"])

    def test_clarification_is_returned_and_carried_to_followup(self):
        agent = Agent(FakeModel([Reply("Which button do you mean?", []),
                                 Reply("I need to inspect the window.", [])] * 2),
                      build(self.root), self.store, Stop(), lambda *_: True)
        self.assertEqual(agent._run_single("Click the button"), "Which button do you mean?")
        agent._run_single("Click the blue button")
        self.assertIn("Previous user request: Click the button", agent.messages[0]["content"])
        self.assertIn("Jarvis asked: Which button do you mean?", agent.messages[0]["content"])

    def test_step_limit(self):
        model = FakeModel([Reply("", [Call("1", "list_files", {})])])
        agent = Agent(model, build(self.root), self.store, Stop(), lambda *_: True, max_steps=1)
        self.assertIn("step limit", agent.run("List the files"))

    def test_model_cannot_act_outside_named_windows(self):
        attempted = []
        tools = build(self.root)
        from dataclasses import replace
        tools["control_action"] = replace(
            tools["control_action"], function=lambda **args: attempted.append(args),
            approval=False)
        model = FakeModel([
            Reply("", [Call("1", "control_action",
                            {"handle": 999, "name": "Find", "action": "invoke"})]),
            Reply("Unable to complete", []),
            Reply("Unable to complete", []),
            Reply("Unable to complete", [])])
        agent = Agent(model, tools, self.store, Stop(), lambda *_: True)
        answer = agent._run_single("In window 12 and window 34, click Find.")
        self.assertIn("incomplete", answer)
        self.assertEqual(attempted, [])

