"""Spoken control of the voice itself: listening, volume, speed, repeat and what was heard."""
import re

from ..models.types import Call

_TABLE = [
    (re.compile(r"(?:stop|quit|pause) listening|go to sleep", re.I), ("listening", "off")),
    (re.compile(r"be quiet|quiet mode|mute yourself|shut up", re.I), ("muted", "on")),
    (re.compile(r"speak (?:up|louder)|(?:speak|talk) louder", re.I), ("volume", "up")),
    (re.compile(r"speak (?:quieter|softer)|(?:speak|talk) quieter", re.I), ("volume", "down")),
    (re.compile(r"speak faster|talk faster|faster", re.I), ("rate", "up")),
    (re.compile(r"speak slower|talk slower|slow down|slower", re.I), ("rate", "down")),
]
_REPEAT = re.compile(r"(?:repeat|say) (?:that|it)(?: again)?|come again|say that again", re.I)
_HEARD = re.compile(r"what did you (?:just )?hear(?: me say)?|what did i (?:just )?say", re.I)


def match_voice(text: str) -> Call | None:
    text = re.sub(r"[.?!,]+$", "", text.strip())
    for pattern, (name, change) in _TABLE:
        if pattern.fullmatch(text):
            return Call("direct", "voice_setting", {"name": name, "change": change})
    if _REPEAT.fullmatch(text):
        return Call("direct", "repeat_last", {})
    if _HEARD.fullmatch(text):
        return Call("direct", "last_heard", {})
    return None
