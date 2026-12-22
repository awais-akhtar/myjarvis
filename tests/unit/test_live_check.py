"""The window list settles a step locally, so the model is asked only when the screen disagrees."""
import tempfile
import unittest
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import MagicMock, patch

from jarvis.agent.live_check import LiveCheck
from jarvis.agent.loop import Agent
from jarvis.agent.observation import Observation
from jarvis.agent.stop import Stop
from jarvis.agent.task import TaskRunner
from jarvis.storage.store import Store


def seen(*titles):
    return Observation(titles[0] if titles else "", 1, {n: t for n, t in enumerate(titles, 1)}, ())


class Clock:
    def __init__(self):
        self.now = 0.0

    def __call__(self):
        return self.now

    def sleep(self, seconds):
        self.now += seconds


class VerdictTests(unittest.TestCase):
    def test_open_and_close_goals_are_judged_by_window_titles(self):
        check = LiveCheck(None)
        self.assertEqual(check.verdict("open notepad", seen("Untitled - Notepad"))[0], True)
        self.assertEqual(check.verdict("open notepad", seen("Desktop"))[0], False)
        self.assertEqual(check.verdict("close notepad", seen("Desktop"))[0], True)
        self.assertEqual(check.verdict("close notepad", seen("Untitled - Notepad"))[0], False)

    def test_other_goals_are_left_to_the_step_itself(self):
        check = LiveCheck(None)
        for goal in ("type hello", "calculate 6 times 7", "save the file", "scroll down"):
            self.assertIsNone(check.verdict(goal, seen("Untitled - Notepad")))
        self.assertIsNone(check.verdict("open notepad", None))


class RescueTests(unittest.TestCase):
    """A failed open or close step is accepted when the windows show it happened; nothing else is ever overturned."""

    def check(self, reported, windows, goal="open notepad", wait=0):
        agent = SimpleNamespace(execute=lambda call: {"title": "Desktop", "handle": 1} if call.name == "active_window"
                                else [{"title": t, "handle": n} for n, t in enumerate(windows, 1)] or [],
                                stop=SimpleNamespace(check=lambda: None))
        return LiveCheck(agent, wait=wait).rescue(goal, reported, seen(*windows))

    def test_a_reported_failure_whose_window_is_there_is_accepted(self):
        outcome = self.check("Task incomplete. Timed out.", ["Untitled - Notepad"])
        self.assertTrue(outcome.startswith("open notepad: done"))

    def test_a_failure_with_no_such_window_stays_a_failure(self):
        self.assertEqual(self.check("Task incomplete. Timed out.", ["Desktop"]), "Task incomplete. Timed out.")

    def test_a_reported_success_is_never_overturned_by_a_missing_title(self):
        # "open my computer" opens a window titled "This PC": no title matches, and the step did succeed.
        self.assertEqual(self.check("Opened.", ["This PC"], goal="open my computer"), "Opened.")

    def test_the_person_and_windows_have_the_last_word(self):
        for reported in ("Stopped because an action was declined.", "Manual action needed. Sign in."):
            self.assertEqual(self.check(reported, ["Untitled - Notepad"]), reported)

    def test_other_goals_are_left_to_the_step_itself(self):
        self.assertEqual(self.check("Task incomplete. no", ["Untitled - Notepad"], goal="type hello"),
                         "Task incomplete. no")

    def test_a_closed_window_is_accepted_the_same_way(self):
        self.assertTrue(self.check("Task incomplete. odd", ["Desktop"], goal="close notepad").endswith("is left."))


class SettleTests(unittest.TestCase):
    def agent(self, appears_after):
        """A desktop where Notepad shows up on the ``appears_after``-th look."""
        looks = {"n": 0}

        def execute(call):
            if call.name == "active_window":
                return {"title": "Desktop", "handle": 1}
            if call.name == "list_windows":
                looks["n"] += 1
                windows = [{"title": "Desktop", "handle": 1}]
                if looks["n"] >= appears_after:
                    windows.append({"title": "Untitled - Notepad", "handle": 2})
                return windows
            return {"controls": []}

        return SimpleNamespace(execute=execute, stop=SimpleNamespace(check=lambda: None)), looks

    def test_it_watches_until_the_window_appears(self):
        agent, looks = self.agent(appears_after=3)
        clock = Clock()
        check = LiveCheck(agent, clock, clock.sleep)
        observation, said = check.settle("open notepad", seen("Desktop"))
        self.assertTrue(said[0])
        self.assertEqual(looks["n"], 3)
        self.assertLess(clock.now, 3.0)

    def test_it_gives_up_after_the_wait(self):
        agent, looks = self.agent(appears_after=10_000)
        clock = Clock()
        _, said = LiveCheck(agent, clock, clock.sleep, wait=1.0, every=0.25).settle("open notepad", seen("Desktop"))
        self.assertFalse(said[0])
        self.assertLessEqual(looks["n"], 5)

    def test_a_met_goal_is_not_watched_at_all(self):
        agent, looks = self.agent(appears_after=1)
        clock = Clock()
        LiveCheck(agent, clock, clock.sleep).settle("open notepad", seen("Untitled - Notepad"))
        self.assertEqual(looks["n"], 0)

    def test_stop_ends_the_watch(self):
        agent, _ = self.agent(appears_after=10_000)
        agent.stop = SimpleNamespace(check=MagicMock(side_effect=InterruptedError("Execution stopped")))
        with self.assertRaises(InterruptedError):
            LiveCheck(agent, Clock(), lambda _s: None).settle("open notepad", seen("Desktop"))


class RunnerTests(unittest.TestCase):
    """What the task runner now does with a step the screen settles."""

    def run_step(self, reported, windows):
        agent = MagicMock()
        agent._run_single.return_value = reported
        agent.live = LiveCheck(agent, wait=0)
        runner = TaskRunner(agent)
        with patch.object(runner, "_inspect", return_value=(seen(*windows), None, [])), \
                patch("jarvis.agent.task.request_plan", return_value=[]):
            result = runner.run("open notepad", [SimpleNamespace(goal="open notepad", expect="")])
        return agent, result

    def test_a_window_that_is_open_ends_a_failed_step_without_a_retry_or_a_new_plan(self):
        agent, result = self.run_step("Task incomplete. Timed out waiting.", ["Untitled - Notepad"])
        self.assertEqual(agent._run_single.call_count, 1)
        self.assertIn("Checked the windows", result)

    def test_a_failed_step_with_no_window_is_retried_as_before(self):
        agent, _ = self.run_step("Task incomplete. Timed out.", ["Desktop"])
        self.assertEqual(agent._run_single.call_count, 2)

    def test_a_step_that_succeeded_is_not_second_guessed(self):
        agent, result = self.run_step("Opened Notepad.", ["Desktop"])
        self.assertEqual(agent._run_single.call_count, 1)
        self.assertNotIn("Task incomplete", result)


class ChainTests(unittest.TestCase):
    """Several orders in one breath: known orders run back to back; windows are read only to rescue a failure."""

    def chain(self, reported, windows, steps):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        agent = Agent(object(), {}, Store(Path(temp.name)), Stop(), lambda *_: True)
        agent.live.wait = 0
        ran = []
        agent._run_single = lambda step, context: ran.append(step) or reported.get(step, "Done.")
        with patch("jarvis.agent.live_check.observe", return_value=(seen(*windows), None)) as looked:
            result = agent._run_steps(" and ".join(steps), steps)
        return result, ran, looked

    def test_a_slow_open_that_reported_failure_lets_the_chain_go_on_when_the_window_is_there(self):
        result, ran, _ = self.chain({"open notepad": "Task incomplete. Timed out."}, ["Untitled - Notepad"],
                                    ["open notepad", "write hello"])
        self.assertEqual(ran, ["open notepad", "write hello"])
        self.assertNotIn("I stopped", result)

    def test_a_real_failure_still_stops_the_chain(self):
        result, ran, _ = self.chain({"open notepad": "Task incomplete. Timed out."}, ["Desktop"],
                                    ["open notepad", "write hello"])
        self.assertEqual(ran, ["open notepad"])
        self.assertIn("I stopped at step 1 of 2", result)

    def test_steps_that_went_well_cost_no_look(self):
        _, ran, looked = self.chain({}, ["Desktop"], ["open notepad", "write hello", "scroll down"])
        self.assertEqual(len(ran), 3)
        looked.assert_not_called()


if __name__ == "__main__":
    unittest.main()
