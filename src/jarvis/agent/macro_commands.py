"""Spoken record and replay: "start recording", "stop recording and call it morning setup", "run morning setup"."""
import re

from ..models.types import Call

_START = re.compile(r"(?:start|begin|turn on) recording(?: (?:a |my )?(?:macro|routine|task))?|"
                    r"record (?:a |my )?(?:macro|routine|task|what i do)|start recording what i do", re.I)
_STOP = re.compile(r"(?:stop|finish|end) recording(?: and (?:call|name|save) it(?: as)?(?: called| named)? (.+))?|"
                   r"save (?:the |this )?recording as (.+)", re.I)
_LIST = re.compile(r"(?:list|show)(?: me)?(?: all)?(?: my| the)? (?:recordings|macros)|"
                   r"(?:what|which) (?:recordings|macros) do i have", re.I)
_DELETE = re.compile(r"(?:delete|remove|forget) (?:the |my )?(?:recording|macro)(?: called| named)? (.+)", re.I)
_EXPLICIT_RUN = re.compile(r"(?:run|play|replay|do) (?:the |my )?(?:recording|macro)(?: called| named)? (.+)", re.I)
_BARE_RUN = re.compile(r"(?:run|play|replay) (?:the |my )?(.+)", re.I)


def _name(text: str) -> str:
    return re.sub(r"\s+", " ", text.strip().strip("'\".,")).lower()


def match_macro(text: str, known=()) -> Call | None:
    """A recording command. A bare "run X" counts only when X is the name of a recording that exists."""
    text = text.strip().rstrip(".!")
    if _START.fullmatch(text):
        return Call("direct", "macro_start", {})
    if found := _STOP.fullmatch(text):
        name = found[1] or found[2]
        return Call("direct", "macro_stop", {"name": _name(name)} if name else {})
    if _LIST.fullmatch(text):
        return Call("direct", "macro_list", {})
    if found := _DELETE.fullmatch(text):
        return Call("direct", "macro_delete", {"name": _name(found[1])})
    if found := _EXPLICIT_RUN.fullmatch(text):
        return Call("direct", "macro_run", {"name": _name(found[1])})
    if (found := _BARE_RUN.fullmatch(text)) and _name(found[1]) in {_name(k) for k in known}:
        return Call("direct", "macro_run", {"name": _name(found[1])})
    return None
