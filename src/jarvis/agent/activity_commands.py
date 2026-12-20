"""Spoken questions about Jarvis's own activity, answered from the audit log."""
import re

from ..models.types import Call

_PERIOD = r"(?: (today|in the last hour|in the last (\d{1,3}) hours|this hour|ever|so far))?"
_DID = re.compile(rf"what (?:did|have) you (?:do|done)(?: with ([a-z0-9 ]+?))?{_PERIOD}", re.I)
_SHOW = re.compile(r"(?:show|open|read)(?: me)?(?: my| the)? activity log", re.I)
_COUNT = re.compile(rf"how many actions(?: did you (?:do|take))?{_PERIOD}", re.I)
_CLEAR = re.compile(r"(?:clear|delete|erase|wipe) (?:my |the )?activity log", re.I)


def _hours(period: str | None, number: str | None) -> int:
    period = (period or "today").lower()
    if number:
        return int(number)
    return {"in the last hour": 1, "this hour": 1, "ever": -1, "so far": 0}.get(period, 0)


def match_activity(text: str) -> Call | None:
    text = re.sub(r"[.?!]+$", "", text.strip())
    if _CLEAR.fullmatch(text):
        return Call("direct", "activity_clear", {})
    if _SHOW.fullmatch(text):
        return Call("direct", "activity_summary", {"hours": 0, "match": ""})
    if found := _DID.fullmatch(text):
        return Call("direct", "activity_summary", {"hours": _hours(found[2], found[3]), "match": found[1] or ""})
    if found := _COUNT.fullmatch(text):
        return Call("direct", "activity_summary", {"hours": _hours(found[1], found[2]), "match": ""})
    return None
