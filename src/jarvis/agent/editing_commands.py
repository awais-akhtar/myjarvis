"""Spoken text editing: "select the last sentence", "copy the second paragraph", "replace budget with plan"."""
import re

from ..models.types import Call

EDITING_ACTIONS = {"edit_text"}
_WHICH = r"first|second|third|fourth|fifth|sixth|seventh|eighth|ninth|tenth|last|\d{1,2}(?:st|nd|rd|th)?"
_COUNT = r"two|three|four|five|\d{1,2}"
_NUMBER = {"two": 2, "three": 3, "four": 4, "five": 5}
_PART = r"word|sentence|line|paragraph"
_SPAN = rf"(?:the )?(?:({_WHICH}) )?(?:({_COUNT}) )?({_PART})s?"
_NAMED = r"(?:the )?(?:word|phrase|text) (.+)"
_VERBS = (("select", r"select|highlight|mark"), ("copy", r"copy"), ("cut", r"cut"),
          ("delete", r"delete|remove|erase|get rid of"), ("bold", r"bold"), ("italic", r"italicize|italicise|italic"),
          ("underline", r"underline"))
_MAKE = re.compile(rf"make {_SPAN} (bold|italic|underlined?)", re.I)
_REPLACE = re.compile(r"replace (?:all |every )?(?:the )?(?:word |phrase )?(.+?) with (.+)", re.I)
_MOVE = re.compile(r"(?:go|move|jump) to (?:the )?(start|beginning|end) of (?:the |this )?"
                   r"(line|document|file|text|page)", re.I)


def _clean(text: str) -> str:
    return text.strip().strip("'\"")


def _count(word: str | None) -> int:
    return _NUMBER.get((word or "").lower()) or (int(word) if word and word.isdigit() else 1)


def _which(word: str | None) -> str:
    word = (word or "last").lower()
    return word.rstrip("stndrh") if word[:1].isdigit() else word


def match_editing(text: str) -> Call | None:
    text = text.strip().rstrip(".!")
    if found := _MAKE.fullmatch(text):
        action = {"b": "bold", "i": "italic", "u": "underline"}[found[4][0].lower()]
        return _span_call(action, found)
    if found := _REPLACE.fullmatch(text):
        return Call("direct", "edit_text", {"action": "replace", "target": _clean(found[1]), "new": _clean(found[2])})
    if found := _MOVE.fullmatch(text):
        where = "start" if found[1].lower() in {"start", "beginning"} else "end"
        return Call("direct", "edit_text", {"action": "move", "part": f"{where} of " + (
            "line" if found[2].lower() == "line" else "document")})
    for action, verbs in _VERBS:
        if found := re.fullmatch(rf"(?:{verbs}) {_SPAN}", text, re.I):
            return _span_call(action, found)
        if found := re.fullmatch(rf"(?:{verbs}) {_NAMED}", text, re.I):
            return Call("direct", "edit_text", {"action": action, "target": _clean(found[1])})
    return None


def _span_call(action: str, found) -> Call:
    return Call("direct", "edit_text", {"action": action, "part": found[3].lower(), "which": _which(found[1]),
                                        "count": _count(found[2])})
