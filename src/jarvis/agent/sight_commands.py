"""Spoken requests to find clickable things by shape, for windows that expose no controls."""
import re

from ..models.types import Call

SIGHT_TOOLS = {"find_boxes_on_screen"}  # looks only; it changes nothing
_FIND = re.compile(r"(?:find (?:the )?(?:buttons|boxes|clickable things) by sight|what (?:boxes|buttons) can you see"
                   r"|show numbers by sight)", re.I)


def match_sight(text: str) -> Call | None:
    if _FIND.fullmatch(text.strip().rstrip(".!?")):
        return Call("direct", "find_boxes_on_screen", {})
    return None
