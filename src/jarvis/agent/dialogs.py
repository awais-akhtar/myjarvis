"""Closing nag screens that sit on top of an application window.

Only buttons that decline or postpone are ever pressed. Accepting terms, activating, installing, paying
and entering credentials stay with the user.
"""
import re
import time
from typing import NamedTuple

from ..models.types import Call
from ..tools.popups import SAFE_BUTTONS

NAG_SCREEN = re.compile(r"activation|licen[cs]e|not activated|welcome|what's new|get started|tip of the day|"
                        r"sign[- ]?in|privacy|cookie|consent", re.I)
# Every screen worth reporting to the planner: nag screens plus dialogs that need a decision.
BLOCKING_SCREEN = re.compile(NAG_SCREEN.pattern + r"|wizard|dialog|save as|confirm|warning|error|update", re.I)
# Screens that need secrets or human verification, which Jarvis must never supply.
CREDENTIAL_SCREEN = re.compile(r"password|credential|captcha|verification code|product key|sign[- ]?in", re.I)
DECLINED = "User declined action"


class Screen(NamedTuple):
    """A blocking screen and the window whose control tree holds it."""
    name: str
    handle: int


def _safe_button(agent, screen) -> str | None:
    """The first safe button the screen really shows, found by reading it so no approval is spent on a guess."""
    found = agent.execute(Call("dismiss", "inspect_window", {"handle": screen.handle, "within": screen.name}))
    controls = found.get("controls", []) if isinstance(found, dict) else []
    shown = {c["name"].casefold() for c in controls if c.get("type") == "Button"}
    return next((button for button in SAFE_BUTTONS if button.casefold() in shown), None)


def dismiss_nag_screens(agent, observation) -> list[str]:
    """Close each nag screen inside the foreground window with the first safe button it offers."""
    closed = []
    for screen in observation.blocking:
        button = _safe_button(agent, screen) if NAG_SCREEN.search(screen.name) else None
        if button is None:
            continue
        result = agent.execute(Call("dismiss", "control_action", {
            "handle": screen.handle, "name": button, "action": "invoke", "within": screen.name}))
        error = result.get("error") if isinstance(result, dict) else None
        if error is None:
            closed.append(screen.name)
        elif error == DECLINED:
            break
    return closed


BLANK_WAIT_SECONDS = 6
OFFICE_APP = re.compile(r"\b(?:Word|Excel|PowerPoint)\b")
BLANK_FILE = re.compile(r"blank (?:document|workbook|presentation)", re.I)


def _wait_for_blank_item(agent, handle, patient) -> list[str]:
    """Blank-file items on the start screen; an Office start screen can take seconds to expose its controls."""
    deadline = time.monotonic() + (BLANK_WAIT_SECONDS if patient else 0)
    while True:
        found = agent.execute(Call("start", "inspect_window", {"handle": handle, "query": "Blank"}))
        controls = found.get("controls", []) if isinstance(found, dict) else []
        items = [c["name"] for c in controls if BLANK_FILE.fullmatch(c["name"])]
        if items or time.monotonic() >= deadline:
            return items
        time.sleep(0.5)


def open_blank_file(agent, observation) -> str | None:
    """Start an empty file from an application's start screen; returns the item pressed, or None.

    Office applications open on a start screen with no document. The caller decides when an empty file is wanted.
    """
    handle = observation.active_handle
    if not isinstance(handle, int) or " - " in observation.active_title:
        return None  # a window titled "Name - App" already holds a document
    items = _wait_for_blank_item(agent, handle, OFFICE_APP.search(observation.active_title))
    if len(items) != 1:
        return None
    result = agent.execute(Call("start", "control_action", {"handle": handle, "name": items[0], "action": "invoke"}))
    if isinstance(result, dict) and "error" in result:
        return None
    agent.last_window = handle
    return items[0]
