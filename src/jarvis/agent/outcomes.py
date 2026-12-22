"""Textual outcome conventions shared by the agent loop and the task runner."""

FAILURE_PREFIXES = ("Task incomplete", "Stopped", "Action declined")
HANDOFF_PREFIX = "Manual action needed"
DECLINED_ANSWER = "Stopped because an action was declined."
# The user or their permissions said no, so asking again or trying another way would override them.
REFUSALS = (DECLINED_ANSWER, "User declined action", "Blocked by your permissions", "Restart declined.")


def is_failure(outcome: str) -> bool:
    return outcome.startswith(FAILURE_PREFIXES)


def was_refused(outcome: str) -> bool:
    return any(refusal in outcome for refusal in REFUSALS)
