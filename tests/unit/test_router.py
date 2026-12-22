"""The model's choice of command is validated before anything runs."""
import unittest
from pathlib import Path
from unittest.mock import MagicMock

from jarvis.agent.commands import key_phrase, match_command, strip_address
from jarvis.agent.loop import Agent
from jarvis.agent.router import SHELL, render, route_command
from jarvis.models.types import Call, Reply
from jarvis.tools.control_session import ControlSession
from jarvis.tools.registry import build


class QueryPolicyTests(unittest.TestCase):
    def test_unrelated_model_script_is_rejected(self):
        proposal = {"command": SHELL, "script": "Get-Culture"}
        self.assertIsNone(render(proposal, "label buttons on my screen"))
        self.assertIsNone(render(proposal, "list drives on my pc"))
        self.assertEqual(render(proposal, "regional format on this computer"), "run powershell Get-Culture")

    def test_only_exact_routine_queries_skip_approval(self):
        controls = ControlSession()
        tool = build(Path.cwd(), controls=controls)["run_command"]
        args = match_command("run powershell Get-Culture").arguments
        self.assertTrue(tool.approval(args))
        controls.routine_enabled = True
        self.assertFalse(tool.approval(args))
        for suffix in ("; Get-Date", " | Get-Member", " $(Get-Date)", "\r\nGet-Date"):
            self.assertTrue(tool.approval(match_command("run powershell Get-Culture" + suffix).arguments))


def model_picks(**arguments):
    slots = {"argument": "", "amount": "", "unit": "", "script": ""}
    agent = MagicMock()
    agent._complete.return_value = Reply("", [Call("1", "choose_command", {**slots, **arguments})])
    return agent


class SentenceCleanupTests(unittest.TestCase):
    def test_natural_wording_reaches_the_same_commands(self):
        self.assertEqual(key_phrase(strip_address("take me back to the previous page")), "alt+left")
        self.assertEqual(strip_address("which day of the week are we on"), "what day is it")
        for spoken, key in {"I want you to open a new tab": "ctrl+t", "could you please reload the page": "f5",
                            "go ahead and save this": "ctrl+s", "let's zoom in a bit": "ctrl+plus",
                            "I'd like you to scroll down a little": "pagedown", "make it bigger": "ctrl+plus"}.items():
            with self.subTest(spoken):
                self.assertEqual(key_phrase(strip_address(spoken)), key)

    def test_ordinary_sentences_are_not_keys(self):
        for text in ("find my keys", "open Notepad", "save it as a.txt", "copy the report to backup"):
            with self.subTest(text):
                self.assertIsNone(key_phrase(strip_address(text)))


class RenderTests(unittest.TestCase):
    def test_words_to_type_must_come_from_the_user(self):
        self.assertEqual(render({"command": "type {argument}", "argument": "hello"}, "please type hello"),
                         "type hello")
        self.assertIsNone(render({"command": "type {argument}", "argument": "rm -rf"}, "please type hello"))

    def test_a_command_needs_a_matching_verb_in_the_sentence(self):
        self.assertIsNone(render({"command": "close this window"}, "get this window out of my way"))
        self.assertEqual(render({"command": "close this window"}, "please close the window"), "close this window")
        self.assertIsNone(render({"command": "type {argument}", "argument": "a poem"}, "write a poem"))

    def test_unlisted_commands_are_refused(self):
        self.assertIsNone(render({"command": "format c:"}, "format c:"))

    def test_reminder_needs_a_number_and_unit(self):
        arguments = {"command": "remind me to {argument} in {amount} {unit}", "argument": "stretch",
                     "amount": "10", "unit": "minutes"}
        self.assertEqual(render(arguments, "ring me to stretch in ten minutes"), "remind me to stretch in 10 minute")
        self.assertIsNone(render({**arguments, "amount": "soon"}, "stretch soon"))

    def test_the_model_may_write_a_single_line_script(self):
        self.assertEqual(render({"command": SHELL, "script": "Get-Date"}, "what is the date on this computer"),
                         "run powershell Get-Date")
        for script in ("a\nb", "x" * 501, "", "Get-Content C:\\Users\\YourUsername\\a.txt", 'Get-Date | Select "x'):
            with self.subTest(script):
                self.assertIsNone(render({"command": SHELL, "script": script}, "show files on my computer"))

    def test_chat_never_becomes_a_shell_command(self):
        self.assertIsNone(render({"command": SHELL, "script": "Get-Random"}, "give me one tip for focusing"))


class PlainTextReplyTests(unittest.TestCase):
    """phi4-mini and similar models answer with the command as text instead of a formal tool call."""

    def route(self, reply_text, request):
        agent = MagicMock()
        agent._complete.return_value = Reply(reply_text, [])
        return route_command(agent, request)

    def test_a_listed_command_in_plain_text(self):
        self.assertEqual(self.route("new tab", "I want you to open a new tab"), "new tab")
        self.assertEqual(self.route('"Zoom In"', "make it bigger"), "zoom in")

    def test_none_and_unlisted_text_do_nothing(self):
        self.assertIsNone(self.route("none", "tell me a joke"))
        self.assertIsNone(self.route("Sure! Here is a joke", "tell me a joke"))

    def test_templates_and_scripts_in_plain_text(self):
        self.assertEqual(self.route("search for cheap flights", "look up cheap flights"), "search for cheap flights")
        self.assertEqual(self.route("remind me to stretch in 10 minutes", "ring me to stretch in 10 minutes"),
                         "remind me to stretch in 10 minute")
        self.assertEqual(self.route("run powershell Get-Date", "what is the date and time on this pc"),
                         "run powershell Get-Date")

    def test_plain_text_obeys_the_same_checks(self):
        self.assertIsNone(self.route("close this window", "get this window out of my way"))
        self.assertIsNone(self.route("type a poem", "write a poem about the sea"))


class PhraseMemoryTests(unittest.TestCase):
    def agent(self, outcome):
        agent = Agent(MagicMock(), {}, MagicMock(), MagicMock(), lambda *_: True)
        agent.store.learned.return_value = None
        agent._complete = model_picks(command="new tab")._complete
        agent.execute = lambda call: {"handle": 7, "title": "Editor"} if call.name == "target_window" else outcome
        return agent

    def test_a_phrase_is_learned_only_after_its_command_succeeds(self):
        agent = self.agent({"pressed": "ctrl+t"})
        agent._run_single("bring up a fresh browser page")
        agent.store.learn.assert_called_once_with("bring up a fresh browser page", "new tab")

    def test_a_failed_command_is_not_learned(self):
        agent = self.agent({"error": "User declined action"})
        agent._run_single("bring up a fresh browser page")
        agent.store.learn.assert_not_called()


class WorkflowPrecedenceTests(unittest.TestCase):
    def test_a_request_that_names_a_file_is_not_taken_by_the_command_interpreter(self):
        agent = Agent(MagicMock(), {}, MagicMock(), MagicMock(), lambda *_: True)
        picker = model_picks(command="new document")
        agent._complete = picker._complete
        request = "Make me a Word document that says 'Hi' and keep a copy as hi.docx"
        self.assertEqual(agent._understood(request), request)
        picker._complete.assert_not_called()


class RoutingTests(unittest.TestCase):
    def test_a_script_becomes_an_approved_run_command(self):
        call = match_command("run powershell Get-PSDrive C")
        self.assertEqual(call.name, "run_command")
        self.assertIn("Get-PSDrive C", call.arguments["argv"])

    def test_chat_is_never_sent_to_the_model(self):
        agent = MagicMock()
        self.assertIsNone(route_command(agent, "explain how tides work"))
        agent._complete.assert_not_called()

    def test_a_failing_model_does_not_break_the_request(self):
        agent = MagicMock()
        agent._complete.side_effect = RuntimeError("model offline")
        self.assertIsNone(route_command(agent, "make a coffee"))

    def test_agent_runs_the_command_the_model_picked(self):
        agent = Agent(MagicMock(), {}, MagicMock(), MagicMock(), lambda *_: True)
        agent.store.learned.return_value = None
        agent._complete = model_picks(command="new tab")._complete
        self.assertEqual(agent._understood("bring up a fresh browser page"), "new tab")


if __name__ == "__main__":
    unittest.main()
