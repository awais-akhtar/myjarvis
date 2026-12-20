"""Spoken clipboard history commands, read by rules."""
import re

from ..models.types import Call

_ORDINALS = {"first": 1, "second": 2, "third": 3, "fourth": 4, "fifth": 5, "sixth": 6, "seventh": 7,
             "eighth": 8, "ninth": 9, "tenth": 10, "1st": 1, "2nd": 2, "3rd": 3, "4th": 4, "5th": 5}
_NUMBERS = {"one": 1, "two": 2, "three": 3, "four": 4, "five": 5, "six": 6, "seven": 7, "eight": 8, "nine": 9,
            "ten": 10}
_START = re.compile(r"(?:start|turn on|begin|enable) (?:my )?clipboard history", re.I)
_EARLIER = re.compile(r"what did i copy (?:earlier|before(?: this| that)?|previously)", re.I)
_PASTE = re.compile(r"paste (?:the )?(\w+)(?: one| copy| item)?", re.I)
_LAST = re.compile(r"show (?:me )?(?:my |the )?last (\w+) cop(?:y|ies)", re.I)
_CLEAR = re.compile(r"(?:clear|delete|wipe) (?:my )?clipboard history", re.I)
_SAVE = re.compile(r"save (?:my )?clipboard history", re.I)


def _number(word: str) -> int | None:
    word = word.lower()
    return _ORDINALS.get(word) or _NUMBERS.get(word) or (int(word) if word.isdigit() else None)


def match_clipboard(text: str) -> Call | None:
    text = re.sub(r"[.?!]+$", "", text.strip())
    if _START.fullmatch(text):
        return Call("direct", "clipboard_history_start", {})
    if _EARLIER.fullmatch(text):
        return Call("direct", "clipboard_history_get", {"number": 2})
    if _CLEAR.fullmatch(text):
        return Call("direct", "clipboard_history_clear", {})
    if _SAVE.fullmatch(text):
        return Call("direct", "clipboard_history_save", {})
    if (found := _LAST.fullmatch(text)) and (count := _number(found[1])):
        return Call("direct", "clipboard_history_list", {"count": count})
    if (found := _PASTE.fullmatch(text)) and (number := _number(found[1])):
        return Call("direct", "clipboard_history_paste", {"number": number})
    return None
