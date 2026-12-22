"""Changing your mind out loud: "no, the other one", "I meant Chrome", "not that, open the calendar".

A correction changes the order that was just given instead of starting a new one. It only counts shortly after an
order that did something, so an ordinary "no, thanks" or a sentence that merely begins with "no" is left alone.
The agent takes back what the order just before it changed (when that can be taken back), then carries out what was
meant; "the other one" is passed on as said, because the interpreter already holds the recent orders it refers to.
"""
import re
import threading
from dataclasses import dataclass

WINDOW_SECONDS = 120
_LEAD = r"(?:(?:no|nope|nah|wait|sorry|oops|hold on)[, ]+)?"
_OTHER = re.compile(rf"{_LEAD}(?:not (?:that|this) one|(?:the )?(?:other|another|next|previous|second|first|last) one|"
                    r"the wrong one|wrong (?:one|window|file|tab|app|folder))(?: please)?", re.I)
_MEANT = re.compile(rf"{_LEAD}(?:i meant|i mean|i said|not that,?(?: i want| i meant)?)\s+(?P<what>\S.*)", re.I)
_NUMBERED = re.compile(r"(?:the )?(?:second|first|last|next|previous) one", re.I)
# "no, open chrome", "actually open edge": a bare "no" or "actually" counts only when an order plainly follows.
_ORDER_VERBS = ("open|close|switch|go|use|type|write|click|select|search|play|show|find|turn|set|make|take|send|"
                "scroll|press|start|launch|read|save|copy|paste|move|pick|choose|look|call|text|email|zoom")
_THEN_ORDER = re.compile(rf"(?:no|nope|nah|wait|sorry|oops|actually|rather|instead)[, ]+"
                         rf"(?P<what>(?:{_ORDER_VERBS})\b.*)", re.I)


@dataclass(frozen=True)
class Correction:
    kind: str  # "other" ("the other one") or "replace" (a new wording of the order)
    request: str  # what to carry out now


def match_correction(text: str) -> Correction | None:
    said = text.strip().rstrip(".!? ")
    if _OTHER.fullmatch(said):
        rest = re.sub(rf"^{_LEAD}", "", said, flags=re.I).removesuffix(" please")
        return Correction("other", rest if _NUMBERED.fullmatch(rest) else "the other one")
    for pattern in (_MEANT, _THEN_ORDER):
        if (found := pattern.fullmatch(said)) and found["what"].strip():
            return Correction("replace", found["what"].strip())
    return None


def meant(correction: Correction, last_order: str) -> str:
    """What to carry out: "I meant Chrome" after "open notepad" is "open Chrome", and a full order stands as it is."""
    what = correction.request
    verbs = re.compile(rf"(?:{_ORDER_VERBS})\b", re.I)
    lead = re.match(rf"(?:{_ORDER_VERBS})\b(?: to| up| on)?", last_order.strip(), re.I)
    if correction.kind == "other" or verbs.match(what) or lead is None:
        return what
    return f"{lead[0].lower()} {what}"


class Interrupted:
    """A correction spoken while Jarvis was still working, held until the work has stopped."""

    def __init__(self):
        self._text, self._lock = "", threading.Lock()

    def submit(self, text: str) -> bool:
        """Keep ``text`` if it is a correction; the caller then stops the work in progress."""
        if match_correction(text) is None:
            return False
        with self._lock:
            self._text = text
        return True

    def take(self) -> str:
        with self._lock:
            text, self._text = self._text, ""
        return text
