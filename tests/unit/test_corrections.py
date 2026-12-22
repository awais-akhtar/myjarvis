"""Changing your mind out loud: what counts as a correction, what it takes back, and how it reruns the order."""
import tempfile
import time
import unittest
from contextlib import contextmanager
from pathlib import Path

from jarvis.agent.corrections import Correction, Interrupted, match_correction, meant
from jarvis.agent.loop import Agent
from jarvis.agent.stop import Stop
from jarvis.storage.store import Store
from jarvis.tools.undo import UndoLog


class MatchTests(unittest.TestCase):
    def test_the_other_one(self):
        for said in ("no, the other one", "not that one", "the other one please", "wrong window",
                     "Nope, the wrong one!"):
            with self.subTest(said):
                self.assertEqual(match_correction(said), Correction("other", "the other one"))

    def test_numbered_choices_keep_their_number(self):
        self.assertEqual(match_correction("no, the second one"), Correction("other", "the second one"))
        self.assertEqual(match_correction("the previous one"), Correction("other", "the previous one"))

    def test_a_new_wording_replaces_the_order(self):
        cases = {"I meant Chrome": "Chrome", "no, i meant the calendar": "the calendar",
                 "no, open chrome": "open chrome", "actually open edge": "open edge",
                 "not that, open the calendar": "open the calendar", "I said close it": "close it",
                 "instead scroll down": "scroll down"}
        for said, request in cases.items():
            with self.subTest(said):
                self.assertEqual(match_correction(said), Correction("replace", request))

    def test_ordinary_sentences_are_not_corrections(self):
        for said in ("no", "no thanks", "no, I do not want that", "open notepad", "actually it is fine", "the weather",
                     "wait", "I meant", "nobody is home", "second hand shops near me"):
            with self.subTest(said):
                self.assertIsNone(match_correction(said))


class MeantTests(unittest.TestCase):
    def test_a_name_takes_the_verb_of_the_order_it_corrects(self):
        self.assertEqual(meant(match_correction("I meant Chrome"), "open notepad"), "open Chrome")
        self.assertEqual(meant(match_correction("I meant the calendar"), "switch to word"), "switch to the calendar")

    def test_a_full_order_stands_as_said(self):
        self.assertEqual(meant(match_correction("no, open chrome"), "switch to word"), "open chrome")

    def test_the_other_one_is_passed_on_as_said(self):
        self.assertEqual(meant(match_correction("no, the other one"), "open the report"), "the other one")

    def test_a_name_after_an_order_without_a_verb_is_left_alone(self):
        self.assertEqual(meant(match_correction("I meant Chrome"), "the report"), "Chrome")


class InterruptedTests(unittest.TestCase):
    def test_only_corrections_are_kept_and_each_is_taken_once(self):
        held = Interrupted()
        self.assertFalse(held.submit("what is the weather"))
        self.assertEqual(held.take(), "")
        self.assertTrue(held.submit("no, the other one"))
        self.assertEqual(held.take(), "no, the other one")
        self.assertEqual(held.take(), "")


class FakeUndo(UndoLog):
    """An undo log whose latest change belongs to a chosen order."""

    def __init__(self, changed_turn=None):
        super().__init__()
        self.said = []
        self.turn = 5
        if changed_turn is not None:
            self.undo = self.fake_undo
            self._steps.append(type("S", (), {"turn": changed_turn})())

    def fake_undo(self, count=1, whole=False):
        self.said.append("undone")
        self._steps.clear()
        return {"undone": 1, "say": "Undone: opened Notepad.", "verified": True}


class AgentTests(unittest.TestCase):
    def agent(self, undo):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        agent = Agent(object(), {}, Store(Path(temp.name)), Stop(), lambda *_: True)
        agent.interpreter, agent.undo_log = object(), undo
        agent.last_order, agent.last_order_at = "open notepad", time.monotonic()
        return agent

    def test_a_correction_takes_back_the_order_before_it_and_reruns_it_changed(self):
        undo = FakeUndo(changed_turn=4)
        agent = self.agent(undo)
        self.assertEqual(agent._corrected("I meant Chrome"), "open Chrome")
        self.assertEqual(undo.said, ["undone"])
        self.assertEqual(agent.correction_note, "Undone: opened Notepad.")

    def test_only_the_order_just_before_is_taken_back(self):
        undo = FakeUndo(changed_turn=2)  # an older order, not the one being corrected
        agent = self.agent(undo)
        self.assertEqual(agent._corrected("no, the other one"), "the other one")
        self.assertEqual(undo.said, [])

    def test_an_old_order_cannot_be_corrected(self):
        agent = self.agent(FakeUndo(changed_turn=4))
        agent.last_order_at -= 1000
        self.assertEqual(agent._corrected("no, open chrome"), "no, open chrome")

    def test_nothing_to_correct_leaves_the_sentence_alone(self):
        agent = self.agent(FakeUndo())
        agent.last_order = ""
        self.assertEqual(agent._corrected("no, the other one"), "no, the other one")

    def test_other_sentences_pass_through(self):
        agent = self.agent(FakeUndo(changed_turn=4))
        self.assertEqual(agent._corrected("what is the weather"), "what is the weather")


class RunCorrectableTests(unittest.TestCase):
    def agent(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        return Agent(object(), {}, Store(Path(temp.name)), Stop(), lambda *_: True)

    def test_a_correction_spoken_midway_stops_the_work_and_reruns_in_its_place(self):
        agent, ran, shown, listened = self.agent(), [], [], []

        def run(request):
            ran.append(request)
            if request == "open notepad":
                agent.interrupted.submit("I meant Chrome")
                agent.stop.stop()
                raise InterruptedError("Execution stopped")
            return f"done: {request}"

        agent.run = run

        @contextmanager
        def listening():
            listened.append("on")
            yield

        self.assertEqual(agent.run_correctable("open notepad", listening, shown.append), "done: I meant Chrome")
        self.assertEqual(ran, ["open notepad", "I meant Chrome"])
        self.assertEqual(shown, ["I meant Chrome"])
        self.assertEqual(len(listened), 2)  # each attempt is listened to again
        self.assertFalse(agent.stop.event.is_set())

    def test_a_plain_stop_still_ends_the_work(self):
        agent = self.agent()

        def run(_request):
            agent.stop.stop()
            raise InterruptedError("Execution stopped")

        agent.run = run
        with self.assertRaises(InterruptedError):
            agent.run_correctable("open notepad")
        self.assertTrue(agent.stop.event.is_set())


if __name__ == "__main__":
    unittest.main()
