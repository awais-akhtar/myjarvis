"""Spoken tab and window commands: "close the last three tabs", "close the other tabs", "keep this on top"."""
import re

from ..models.types import Call

_NUMBER = {"a": 1, "one": 1, "two": 2, "three": 3, "four": 4, "five": 5, "six": 6, "seven": 7, "eight": 8, "nine": 9,
           "ten": 10}
_COUNT = rf"(\d{{1,2}}|{'|'.join(_NUMBER)})"
_FEW = re.compile(rf"close (?:the )?(last|first) (?:{_COUNT} )?tabs?", re.I)
_OTHERS = re.compile(r"close (?:all )?(?:the )?other tabs|close (?:all )?(?:the )?(?:tabs )?(?:except|but) (?:this|the "
                     r"(?:current|open)) (?:one|tab)|close everything but this tab", re.I)
_PIN = re.compile(r"(?:pin|keep|put|set) (?:this|it|the window)(?: window)?(?: always)? on top|always on top|"
                  r"keep (?:this|it) above(?: the rest| everything)?", re.I)
_UNPIN = re.compile(r"(?:unpin|stop keeping)(?: this| it| the window)?(?: window)?(?: on top)?|"
                    r"(?:remove|turn off) always on top", re.I)


def match_tabs(text: str) -> Call | None:
    text = text.strip().rstrip(".!")
    if found := _FEW.fullmatch(text):
        word = (found[2] or "1").lower()
        return Call("direct", "close_tabs", {"which": found[1].lower(), "count": _NUMBER.get(word) or int(word)})
    if _OTHERS.fullmatch(text):
        return Call("direct", "close_tabs", {"which": "others"})
    if _UNPIN.fullmatch(text):
        return Call("direct", "window_pin", {"on": False})
    if _PIN.fullmatch(text):
        return Call("direct", "window_pin", {"on": True})
    return None
