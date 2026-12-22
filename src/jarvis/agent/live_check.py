"""A quick look at the window list when a step reports failure, so the model is asked only if the screen agrees.

Windows already knows which windows exist, so "did Notepad open?" needs no screenshot and no model. A step that
opened or closed a window and reports failure (too slow, a dialog in the way, a vague answer) is checked against the
window list, watching for a short while because a program takes a moment to appear. When the windows show the goal is
met, the step is accepted: no retry and no new plan. Only that direction is trusted. A window's title often differs from
what was asked for ("open my computer" shows "This PC"), so a step that reports success is never failed because no
title matched. Goals that window titles cannot judge are left exactly as the step reported them.
"""
import time

from .observation import observe
from .outcomes import HANDOFF_PREFIX, is_failure, was_refused
from .solver import window_check

WAIT_SECONDS = 3.0
EVERY_SECONDS = 0.25


class LiveCheck:
    def __init__(self, agent, clock=time.monotonic, sleep=time.sleep, wait=None, every=EVERY_SECONDS):
        self.agent, self.clock, self.sleep, self.every = agent, clock, sleep, every
        self.wait = WAIT_SECONDS if wait is None else wait
        self.enabled = True

    @staticmethod
    def verdict(goal: str, observation):
        """(met, what the windows show) for an open or close goal; None when titles cannot tell."""
        return window_check(goal, list(observation.windows.values())) if observation else None

    def settle(self, goal: str, observation):
        """Watch for up to ``wait`` seconds while the goal is not met yet; returns (observation, verdict)."""
        said = self.verdict(goal, observation)
        deadline = self.clock() + self.wait
        while said is not None and not said[0] and self.clock() < deadline:
            self.agent.stop.check()
            self.sleep(self.every)
            seen, _ = observe(self.agent)
            if seen is not None:
                observation, said = seen, self.verdict(goal, seen)
        return observation, said

    def rescue(self, goal: str, reported: str, seen=None) -> str:
        """``reported`` for a step, or "done" when it failed but the windows show an open or close goal is met."""
        if (not self.enabled or not is_failure(reported) or HANDOFF_PREFIX in reported or was_refused(reported)
                or window_check(goal, []) is None):
            return reported
        _, said = self.settle(goal, seen or observe(self.agent)[0])
        return f"{goal}: done. Checked the windows: {said[1]}." if said and said[0] else reported
