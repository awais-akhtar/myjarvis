"""Spoken self-check requests, read by rules."""
import re

from ..models.types import Call

_MIC = re.compile(r"check (?:your|the|my) (?:mic|microphone)", re.I)
_ALL = re.compile(r"are you (?:working|ok|okay|alright)|(?:run|do) (?:a )?self[- ]?check|check yourself|"
                  r"run (?:a )?(?:health|system) check", re.I)


def match_selfcheck(text: str) -> Call | None:
    text = re.sub(r"[.?!]+$", "", text.strip())
    if _MIC.fullmatch(text):
        return Call("direct", "self_check", {"only": "microphone"})
    if _ALL.fullmatch(text):
        return Call("direct", "self_check", {"only": ""})
    return None
