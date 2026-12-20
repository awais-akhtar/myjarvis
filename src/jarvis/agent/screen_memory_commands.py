"""Spoken control of screen memory, read by rules so that turning it on or off never depends on a model's guess."""
import re

from ..models.types import Call

_UNITS = {"minute": 1, "hour": 60, "day": 1440}
_START = re.compile(r"(?:start|begin|turn on|enable) (?:remembering|recording|saving) (?:my |the )?screen"
                    r"|(?:turn on|enable|start) screen memory", re.I)
_STOP = re.compile(r"(?:stop|quit|turn off|disable) (?:remembering|recording|saving)(?: (?:my |the )?screen)?"
                   r"|(?:turn off|disable|stop) screen memory", re.I)
_PAUSE = re.compile(r"pause (?:my |the )?(?:screen memory|remembering)", re.I)
_RESUME = re.compile(r"resume (?:my |the )?(?:screen memory|remembering)", re.I)
_STATUS = re.compile(r"what (?:do you|have you) remember(?:ed)? about my screen|screen memory status", re.I)
_SEARCH = re.compile(r"(?:what was i (?:looking at|reading|doing) (?:about|on|with)|when did i (?:see|read|look at)|"
                     r"search my screen (?:history|memory) for|find on my screen history) (.+)", re.I)
_FORGET_LAST = re.compile(r"forget (?:the )?(?:last|past) (?:(\d{1,4}|an?|one) )?(minute|hour|day)s?"
                          r"(?: of (?:my )?screen(?: memory)?)?", re.I)
_FORGET_ALL = re.compile(r"forget (?:everything|all)(?: you remember)?(?: about my screen| from my screen)?", re.I)
_EXCLUDE = re.compile(r"(?:don'?t|do not) remember (.+)", re.I)


def match_screen_memory(text: str) -> Call | None:
    text = re.sub(r"[.?!]+$", "", text.strip())
    for pattern, name in ((_START, "memory_start"), (_RESUME, "memory_start"), (_STOP, "memory_stop"),
                          (_STATUS, "memory_status")):
        if pattern.fullmatch(text):
            return Call("direct", name, {})
    if _PAUSE.fullmatch(text):
        return Call("direct", "memory_stop", {"pause": True})
    if found := _SEARCH.fullmatch(text):
        return Call("direct", "memory_search", {"query": found[1].strip()})
    if found := _FORGET_LAST.fullmatch(text):
        count = found[1]
        amount = 1 if not count or count.lower() in ("a", "an", "one") else int(count)
        return Call("direct", "memory_forget", {"minutes": amount * _UNITS[found[2].lower()]})
    if _FORGET_ALL.fullmatch(text):
        return Call("direct", "memory_forget", {"everything": True})
    if found := _EXCLUDE.fullmatch(text):
        return Call("direct", "memory_exclude", {"word": found[1].strip()})
    return None
