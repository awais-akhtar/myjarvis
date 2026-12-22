"""Plan, act, observe and recover: the task loop for multi-step desktop requests."""
import time
from collections import deque

from .dialogs import dismiss_nag_screens, open_blank_file
from .intents import requested_verbs
from .observation import observe, requires_manual_handoff
from .outcomes import HANDOFF_PREFIX, is_failure, was_refused
from .planner import InvalidPlan, initial_plan, request_plan

RETRIES_PER_STEP = 1
SETTLE_SECONDS = 4
LATE_NAG_SECONDS = 2.5
MAX_REPLANS = 2


class TaskRunner:
    """Run planned steps, checking the desktop after each one and replanning on failure."""

    def __init__(self, agent):
        self.agent = agent

    def run(self, request: str, steps=None) -> str:
        with self.agent.takeover.watching():  # the person can take over between steps, not only during one
            return self._run(request, steps)

    def _run(self, request: str, steps=None) -> str:
        agent = self.agent
        agent.stop.check()
        try:
            steps = steps or initial_plan(agent, request)
        except InvalidPlan as error:
            return f"Task incomplete. {error}"
        queue, completed, notes = deque(steps), [], []
        exhausted = set()
        retries = replans = 0
        before, blocked, closed = self._inspect(steps)
        if blocked:
            return blocked
        notes = self._closed_notes(closed)
        while queue:
            agent.stop.check()
            step = queue[0]
            key = " ".join(step.goal.casefold().split()).rstrip(".!")
            if key in exhausted:
                return self._summary(completed, "Task incomplete. The new plan repeated an exhausted step.")
            outcome = agent._run_single(step.goal, self._context(request, completed, notes, step))
            after, blocked, closed = self._inspect(list(queue)[1:])
            if blocked:
                return blocked
            outcome = agent.live.rescue(step.goal, outcome, after)
            if after:
                notes = [f"New window appeared: {title!r}. Handle it before continuing."
                         for title in after.appeared_since(before)]
                notes += self._closed_notes(closed)
                notes += filter(None, [after.focus_note(agent.last_window)])
                notes += [f"A screen is blocking the window: {screen.name!r}. Answer or close it first."
                          for screen in after.blocking]
            before = after or before
            if HANDOFF_PREFIX in outcome or (is_failure(outcome) and was_refused(outcome)):
                return self._summary(completed, outcome)  # only the user can continue, so retrying is pointless
            if not is_failure(outcome):
                completed.append(f"{step.goal} -> {outcome[:200]}")
                queue.popleft()
                retries = 0
                continue
            if getattr(agent, "risky", False) is True:
                return self._summary(completed, outcome + " I stopped to avoid repeating a sensitive action.")
            if retries < RETRIES_PER_STEP:
                retries += 1
                notes.append(f"The previous attempt failed: {outcome}")
                continue
            exhausted.add(key)
            if replans >= MAX_REPLANS:
                return self._summary(completed, outcome)
            replans += 1
            try:
                revised = request_plan(agent, request, completed=completed, failure=outcome,
                                       observation=after.describe() if after else "")
            except InvalidPlan as error:
                return self._summary(completed, f"Task incomplete. {error}")
            if not revised:
                return self._summary(completed, outcome)
            queue, retries, notes = deque(revised), 0, []
        return "\n".join(completed)

    def _inspect(self, remaining):
        """Observe the desktop and clear what blocks it: nag screens, then a start screen the next steps need past."""
        observation, error = observe(self.agent)
        closed = dismiss_nag_screens(self.agent, observation) if observation else []
        if closed:
            observation, error = self._settled()  # the start screen is only reachable once nothing covers it
        if observation and self._edits_a_new_file(remaining) and (opened := open_blank_file(self.agent, observation)):
            closed.append(f"start screen (pressed {opened!r})")
            time.sleep(LATE_NAG_SECONDS)  # an application can raise its nag screen well after it starts
            observation, error = self._settled()
            closed += dismiss_nag_screens(self.agent, observation) if observation else []
            if closed:
                observation, error = self._settled()
        return observation, self._handoff(observation, error), closed

    def _settled(self):
        """Observe again, waiting briefly while the foreground window has no title (focus is still moving)."""
        deadline = time.monotonic() + SETTLE_SECONDS
        while True:
            observation, error = observe(self.agent)
            if error or (observation and observation.active_title) or time.monotonic() >= deadline:
                return observation, error
            time.sleep(0.4)

    @staticmethod
    def _edits_a_new_file(steps) -> bool:
        """Whether the work still to do types or saves into a file but never opens an existing one."""
        verbs = {verb for step in steps for verb in requested_verbs(step.goal)}
        return bool(verbs & {"type", "save"}) and not verbs & {"open", "launch", "select"}

    @staticmethod
    def _closed_notes(closed):
        return [f"Cleared the {name!r} screen that was in the way." for name in closed]

    @staticmethod
    def _handoff(observation, error):
        """A hand-off message when Windows or an application needs the user, else None."""
        if requires_manual_handoff(error):
            return f"{HANDOFF_PREFIX}. {error}"
        screen = observation.handoff_screen() if observation else None
        if screen:
            return (f"{HANDOFF_PREFIX}. {screen!r} needs your own input, such as a password, sign-in or "
                    "verification. Complete it, then repeat the request.")
        return None

    @staticmethod
    def _context(request, completed, notes, step) -> str:
        lines = [f"Overall request: {request}"]
        if groups := getattr(step, "groups", ()):
            lines.append("Current group: " + " / ".join(groups))
        if completed:
            lines.append("Steps already completed:\n" + "\n".join(f"- {c}" for c in completed))
        lines.append(f"Current step: {step.goal}")
        if step.expect:
            lines.append(f"Expected result: {step.expect}")
        return "\n".join(lines + notes)

    @staticmethod
    def _summary(completed, failure) -> str:
        done = "\n".join(completed)
        return (done + "\n" if done else "") + failure
