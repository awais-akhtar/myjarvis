"""Spoken record and replay: "start recording", "stop recording and call it morning setup", "run morning setup"."""
import re

from ..models.types import Call

_START = re.compile(r"(?:start|begin|turn on) recording(?: (?:a |my )?(?:macro|routine|task))?|"
                    r"record (?:a |my )?(?:macro|routine|task|what i do)|start recording what i do", re.I)
_STOP = re.compile(r"(?:stop|finish|end) recording(?: and (?:call|name|save) it(?: as)?(?: called| named)? (.+))?|"
                   r"save (?:the |this )?recording as (.+)", re.I)
_LIST = re.compile(r"(?:list|show)(?: me)?(?: all)?(?: my| the)? (?:recordings|macros|routines)|"
                   r"(?:what|which) (?:recordings|macros|routines) do i have", re.I)
_DELETE = re.compile(r"(?:delete|remove|forget) (?:the |my )?(?:recording|macro|routine)(?: called| named)? (.+)",
                     re.I)
_EXPLICIT_RUN = re.compile(r"(?:run|play|replay|do) (?:the |my )?(?:recording|macro)(?: called| named)? (.+)", re.I)
_ROUTINE = re.compile(r"(?:run|play|replay|do|start) (?:the |my )?(.+?) routine", re.I)
# "remember that as netflix night", "save the last 5 steps as morning", "call that my setup"
_SAVE_LAST = re.compile(r"(?:remember|save|keep|store) (?:that|this|it|what (?:you|i) just (?:did|said))"
                        r"(?: as| under)? (?:my |the )?(.+?)(?: routine)?|"
                        r"(?:remember|save|keep) (?:the )?last (\d{1,2}|two|three|four|five|six|seven|eight|nine|ten) "
                        r"(?:steps?|things?|actions?|orders?)(?: as| under)? "
                        r"(?:my |the )?(.+?)(?: routine)?|call (?:that|this|it) (?:my |the )?(.+?)(?: routine)?", re.I)
_NUMBERS = {"two": 2, "three": 3, "four": 4, "five": 5, "six": 6, "seven": 7, "eight": 8, "nine": 9, "ten": 10}
_BARE_RUN = re.compile(r"(?:run|play|replay) (?:the |my )?(.+)", re.I)


def _name(text: str) -> str:
    return re.sub(r"\s+", " ", text.strip().strip("'\".,")).lower()


def match_macro(text: str, known=()) -> Call | None:
    """A recording command. A bare "run X" counts only when X is the name of a recording that exists."""
    text = text.strip().rstrip(".!")
    if re.match(r"remember that\s+(?!(?:as|under)\s)", text, re.I):
        return None
    if _START.fullmatch(text):
        return Call("direct", "macro_start", {})
    if found := _STOP.fullmatch(text):
        name = found[1] or found[2]
        return Call("direct", "macro_stop", {"name": _name(name)} if name else {})
    if found := _SAVE_LAST.fullmatch(text):
        count = found[2]
        name = found[1] or found[3] or found[4]
        return Call("direct", "macro_save_last", {"name": _name(name), "count": _NUMBERS.get(count) or int(count or 0)})
    if _LIST.fullmatch(text):
        return Call("direct", "macro_list", {})
    if found := _DELETE.fullmatch(text):
        return Call("direct", "macro_delete", {"name": _name(found[1])})
    if found := _EXPLICIT_RUN.fullmatch(text):
        return Call("direct", "macro_run", {"name": _name(found[1])})
    if (found := _ROUTINE.fullmatch(text)) and _name(found[1]) in {_name(k) for k in known}:
        return Call("direct", "macro_run", {"name": _name(found[1])})
    if (found := _BARE_RUN.fullmatch(text)) and _name(found[1]) in {_name(k) for k in known}:
        return Call("direct", "macro_run", {"name": _name(found[1])})
    return None
