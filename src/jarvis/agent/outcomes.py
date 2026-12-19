"""Textual outcome conventions shared by the agent loop and the task runner."""

FAILURE_PREFIXES = ("Task incomplete", "Stopped", "Action declined")
HANDOFF_PREFIX = "Manual action needed"


def is_failure(outcome: str) -> bool:
    return outcome.startswith(FAILURE_PREFIXES)
