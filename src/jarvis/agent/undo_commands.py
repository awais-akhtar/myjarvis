"""Spoken undo: "undo that", "undo the last three things"."""
import re

from ..models.types import Call

NUMBERS = {"one": 1, "two": 2, "three": 3, "four": 4, "five": 5, "six": 6, "seven": 7, "eight": 8, "nine": 9,
           "ten": 10}
_COUNT = rf"(\d{{1,2}}|{'|'.join(NUMBERS)})"
_THINGS = r"(?:things?|actions?|changes?|steps?)"
# A bare "undo" is left alone: inside an editor it means Ctrl+Z.
_UNDO = re.compile(
    rf"(?:undo|revert|take back) (?:that|it|this|the last(?: {_COUNT})?(?: {_THINGS})?|"
    rf"(?:the )?last {_COUNT} {_THINGS}|{_COUNT} {_THINGS})|take that back|put (?:that|it) back", re.I)


def match_undo(text: str) -> Call | None:
    found = _UNDO.fullmatch(text.strip().rstrip(".!"))
    if not found:
        return None
    word = next((g for g in found.groups() if g), "1").lower()
    return Call("direct", "undo", {"count": NUMBERS.get(word) or int(word)})
