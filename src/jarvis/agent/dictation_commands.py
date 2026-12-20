"""Spoken switches for dictation mode. The text itself is handled by ``Dictation.process``, not by rules."""
import re

from ..models.types import Call

_START = re.compile(r"(?:start|begin|turn on|enable) dictation(?: mode)?|dictation (?:on|mode)", re.I)
_STOP = re.compile(r"(?:stop|end|finish|turn off|disable) dictation(?: mode)?|dictation off", re.I)


def match_dictation(text: str) -> Call | None:
    text = re.sub(r"[.?!]+$", "", text.strip())
    if _START.fullmatch(text):
        return Call("direct", "start_dictation", {})
    if _STOP.fullmatch(text):
        return Call("direct", "stop_dictation", {})
    return None
