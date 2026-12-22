"""Spoken control of the opt-in proactive tips and the habits behind them."""
import re

from ..models.types import Call

_ON = re.compile(r"turn on proactive (?:tips|notices|alerts)", re.I)
_OFF = re.compile(r"turn off proactive (?:tips|notices|alerts)", re.I)
_STATUS = re.compile(r"what proactive (?:tips|notices|alerts) (?:are|is) on", re.I)
_USUAL = re.compile(r"what do i (?:usually|normally) (?:do|open)(?: (?:now|at this (?:time|hour)|around now))?", re.I)
_FORGET = re.compile(r"forget my habits", re.I)


def match_proactive(text: str) -> Call | None:
    text = re.sub(r"[.?!]+$", "", text.strip())
    for pattern, action in ((_ON, "on"), (_OFF, "off"), (_STATUS, "status"), (_USUAL, "usual"), (_FORGET, "forget")):
        if pattern.fullmatch(text):
            return Call("direct", "proactive_tips", {"action": action})
    return None
