"""Regression tests for chains, "do that again" and the model interpreter."""
import unittest
from unittest.mock import MagicMock, patch

from jarvis.agent import loop
from jarvis.agent.chains import split_orders
from jarvis.agent.commands import match_command, match_front_command
from jarvis.agent.intents import split_actions
from jarvis.models.types import Call
from jarvis.tools.base import Tool


def known(part):
    return match_command(part) or match_front_command(part, 0)


def orders(sentence, loose=None):
    return split_orders(sentence, known, loose)


def agent():
    made = loop.Agent(MagicMock(), {}, MagicMock(), MagicMock(), MagicMock(return_value=False))
    made.interpreter = MagicMock()
    made.interpreter.decide.return_value = (None, "")
    return made


def acting(made, tool):
    """Make every order run one fake tool, without any routing or desktop."""
    ran = []
    made.tools[tool] = Tool("fake", lambda: ran.append(tool) or {}, {})

    def route(request, context=""):
        made.execute(Call("t", tool, {}))
        return "done"

    made._run_single = route
    made.store.memories.return_value = []
    made.store.learned.return_value = None
    return ran


class Chains(unittest.TestCase):
    def test_names_that_contain_and_stay_whole(self):
        for said in ("find and replace", "search for undo and redo", "write a story about cut and paste"):
            self.assertIsNone(orders(said), said)

    def test_dots_inside_names_do_not_break_a_chain(self):
        self.assertEqual(orders("go to youtube.com and scroll down"), ["go to youtube.com", "scroll down"])

    def test_apostrophes_are_not_quotes(self):
        said = "write it's done then save it then open John's folder"
        self.assertEqual(orders(said), ["write it's done", "save it", "open John's folder"])
        self.assertEqual(len(split_actions("open it's folder then close John's window")), 2)

    def test_a_wait_is_an_order(self):
        self.assertEqual(orders("open notepad then wait two seconds then write hi"),
                         ["open notepad", "wait two seconds", "write hi"])


@patch.object(loop, "handle_personal", lambda *a, **k: None)
class Again(unittest.TestCase):
    def test_a_question_is_not_what_gets_repeated(self):
        made = agent()
        ran = acting(made, "press_key")
        made._route("refresh the page")
        made._run_single = lambda request, context="": "Paris."
        made._route("what is the capital of France")
        self.assertEqual(made.last_order, "refresh the page")
        self.assertEqual(len(ran), 1)

    def test_deleting_and_closing_are_not_repeated(self):
        for said, tool in (("delete that", "delete_typed"), ("close this tab", "press_key"),
                           ("click Send", "control_action")):
            made = agent()
            ran = acting(made, tool)
            made._route(said)
            self.assertIn("Say it again in full", made._route("do that again"), said)
            self.assertEqual(len(ran), 1, said)


class Interpreting(unittest.TestCase):
    def test_stop_is_not_swallowed(self):
        made = agent()
        made.interpreter.decide.side_effect = InterruptedError("Execution stopped")
        with self.assertRaises(InterruptedError):
            made._interpret("play it")

    def test_remarks_and_longer_tasks_are_not_taken(self):
        made = agent()
        for said in ("that was a great movie", "close the window then save the report",
                     "click Save in window 12"):
            made.request = said
            self.assertIsNone(made._interpret(said), said)
        made.interpreter.decide.assert_not_called()

    def test_a_chain_stops_when_the_model_cannot_tell_which(self):
        made = agent()
        made.interpreter.decide.return_value = (None, "I could not tell which one you mean.")
        done = []

        def single(request, context=""):
            done.append(request)
            return made._interpret(request)

        made._run_single = single
        made._run_steps("x", ["play it", "save it"])
        self.assertEqual(done, ["play it"])


class Guesses(unittest.TestCase):
    def test_a_guess_does_not_press_send_or_delete(self):
        from jarvis.agent.interpreter import Interpreter

        brain = Interpreter(lambda: ({"handle": 1}, [("Delete", 1, 1)]))
        self.assertIsNone(brain._translate("click_item", {"number": 1}, {}, [("Delete", 1, 1)], "that one")[0])
        self.assertIsNotNone(brain._translate("click_item", {"number": 1}, {}, [("Delete", 1, 1)], "delete it")[0])


if __name__ == "__main__":
    unittest.main()


class UnmatchedScreenWishTests(unittest.TestCase):
    """A loose order nothing on screen matched gets a useful answer, not a chat refusal."""

    def ask(self, request):
        made = agent()
        made._chat = lambda: "chat"
        made._understood = lambda words: words
        made.planning = False
        return made._run_single(request)

    def test_a_wish_for_something_on_screen(self):
        for request in ("I want something scary", "I'd like a comedy", "I feel like something funny"):
            with self.subTest(request):
                self.assertIn("show numbers", self.ask(request))

    def test_questions_and_chat_still_reach_the_model(self):
        for request in ("what is the capital of France", "I want to know how planes fly", "tell me more",
                        "I want your opinion", "I want to be a doctor", "I want something, what would you suggest?"):
            with self.subTest(request):
                self.assertEqual(self.ask(request), "chat")
