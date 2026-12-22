"""A few seconds to cancel a send or a permanent delete, ended by the same Stop as everything else."""
import tempfile
import unittest
from pathlib import Path

from jarvis.agent.countdown import Countdown, purpose
from jarvis.agent.loop import Agent
from jarvis.models.types import Call
from jarvis.storage.store import Store
from jarvis.tools.base import Tool


class FakeEvent:
    """Waits take no time; ``cancel_at`` is the wait (1, 2, ...) at which the person says stop."""

    def __init__(self, cancel_at=None):
        self.waits, self.cancel_at, self.set_now = 0, cancel_at, False

    def wait(self, _seconds):
        self.waits += 1
        self.set_now = self.set_now or self.waits == self.cancel_at
        return self.set_now

    def is_set(self):
        return self.set_now


class FakeStop:
    def __init__(self, cancel_at=None):
        self.event = FakeEvent(cancel_at)
        self.paused = FakeEvent()

    def check(self):
        if self.event.set_now:
            raise InterruptedError("Execution stopped")


def never_sends(_call):
    return False


class PurposeTests(unittest.TestCase):
    def test_what_is_announced(self):
        self.assertEqual(purpose(Call("1", "empty_recycle_bin", {}), never_sends), "empty the Recycle Bin")
        self.assertEqual(purpose(Call("1", "remove_entry", {"kind": "note"}), never_sends), "delete that entry")
        self.assertEqual(purpose(Call("1", "file_task", {"action": "delete", "path": "a"}), never_sends),
                         "delete those files")
        self.assertEqual(purpose(Call("1", "steer_send", {}), lambda c: c.name == "steer_send"), "send it")

    def test_things_that_can_be_undone_get_no_countdown(self):
        for call in (Call("1", "open_app", {"app": "notepad"}), Call("1", "write_text", {"text": "hello"}),
                     Call("1", "file_task", {"action": "append", "path": "a", "text": "x"}),
                     Call("1", "water_log", {"value": "250"})):
            self.assertEqual(purpose(call, never_sends), "")


class CountdownTests(unittest.TestCase):
    def test_it_waits_the_seconds_and_says_what_will_happen(self):
        stop, said = FakeStop(), []
        countdown = Countdown(stop, said.append, seconds=3)
        self.assertTrue(countdown.allows(Call("1", "empty_recycle_bin", {}), never_sends))
        self.assertEqual(stop.event.waits, 3)
        self.assertEqual(len(said), 1)
        self.assertIn("empty the Recycle Bin in 3 seconds", said[0])
        self.assertIn("Escape twice", said[0])

    def test_stopping_during_the_countdown_cancels_the_action(self):
        stop = FakeStop(cancel_at=2)
        self.assertFalse(Countdown(stop, seconds=3).allows(Call("1", "empty_recycle_bin", {}), never_sends))
        self.assertEqual(stop.event.waits, 2)

    def test_an_ordinary_action_does_not_wait(self):
        stop = FakeStop()
        self.assertTrue(Countdown(stop, seconds=3).allows(Call("1", "open_app", {}), never_sends))
        self.assertEqual(stop.event.waits, 0)

    def test_zero_seconds_or_switched_off_never_waits(self):
        switched_off = Countdown(FakeStop(), seconds=3)
        switched_off.enabled = False
        for countdown in (Countdown(FakeStop(), seconds=0), switched_off):
            self.assertTrue(countdown.allows(Call("1", "empty_recycle_bin", {}), never_sends))
            self.assertEqual(countdown.stop.event.waits, 0)

    def test_it_is_silent_without_a_speaker(self):
        self.assertTrue(Countdown(FakeStop(), None, seconds=2).allows(Call("1", "remove_entry", {}), never_sends))


class AgentCountdownTests(unittest.TestCase):
    """The agent holds a destructive tool for the countdown, and a cancel means the tool never ran."""

    def make(self, cancel_at):
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.ran = []

        def recycle():
            self.ran.append("deleted")
            return {"say": "Deleted.", "verified": True}

        tools = {"empty_recycle_bin": Tool("Empty the bin.", recycle, {}, ())}
        agent = Agent(object(), tools, Store(Path(self.temp.name)), FakeStop(cancel_at), lambda *_: True)
        agent.countdown.seconds = 3
        return agent

    def test_nothing_is_deleted_when_the_countdown_is_cancelled(self):
        agent = self.make(cancel_at=2)
        result = agent.execute(Call("1", "empty_recycle_bin", {}))
        self.assertIn("Cancelled during the countdown", result["error"])
        self.assertEqual(self.ran, [])

    def test_it_is_deleted_when_nobody_cancels(self):
        agent = self.make(cancel_at=None)
        self.assertTrue(agent.execute(Call("1", "empty_recycle_bin", {}))["verified"])
        self.assertEqual(self.ran, ["deleted"])


if __name__ == "__main__":
    unittest.main()
