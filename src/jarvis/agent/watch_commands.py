"""Spoken watching: "tell me when X appears", "when Download complete appears, click Open"."""
import re

from ..models.types import Call

_STOP = re.compile(r"stop watching(?: (?:the )?screen)?|cancel (?:the )?watch(?:es)?|forget the watch", re.I)
_LIST = re.compile(r"what are you watching(?: for)?|what (?:are you|is) (?:watching|looking for)", re.I)
_TELL = re.compile(r"(?:tell|let|notify|ping) me when (.+?) (appears|disappears|goes away|is gone|shows up)"
                   r"(?: on (?:the |my )?screen)?(?: for (\d{1,2}) minutes)?", re.I)
_CLICK = re.compile(r"when (.+?) (appears|shows up)(?: on (?:the |my )?screen)?,? (?:then )?click (?:on )?"
                    r"(?:it|(?:the )?(?:word |button )?(.+?))(?: for (\d{1,2}) minutes)?", re.I)
_CONDITION = {"appears": "appears", "shows up": "appears", "disappears": "disappears", "goes away": "disappears",
              "is gone": "disappears"}


def match_watch(text: str) -> Call | None:
    text = text.strip().rstrip(".!")
    if found := re.fullmatch(r"(?:tell|notify|remind) me when (?:my |the )?battery (?:is |falls |goes |gets )?"
                             r"(below|above) (\d{1,3})\s*(?:%|percent)", text, re.I):
        return Call("direct", "watch_condition", {"condition": found[1].lower(), "threshold": int(found[2])})
    if found := re.fullmatch(r"(?:tell|notify|remind) me when (?:i am|i'm|(?:the |my )?(?:computer|pc) is) "
                             r"idle for (\d{1,2}) minutes?", text, re.I):
        return Call("direct", "watch_condition", {"condition": "idle", "threshold": int(found[1])})
    if re.fullmatch(r"(?:watch|monitor) (?:my |the )?download|(?:tell|notify) me when (?:my |the )?download "
                    r"(?:finishes|completes|is done)", text, re.I):
        return Call("direct", "watch_download", {})
    if _STOP.fullmatch(text):
        return Call("direct", "stop_watching", {})
    if _LIST.fullmatch(text):
        return Call("direct", "list_watches", {})
    if found := _CLICK.fullmatch(text):
        words = found[1].strip("'\"")
        arguments = {"text": words, "condition": "appears", "action": "click"}
        if found[4]:
            arguments["minutes"] = int(found[4])
        if found[3]:  # a different word is to be clicked: watch for the first, then click the second
            arguments["target"] = found[3].strip("'\"")
        return Call("direct", "watch_screen", arguments)
    if found := _TELL.fullmatch(text):
        arguments = {"text": found[1].strip("'\""), "condition": _CONDITION[found[2].lower()], "action": "tell"}
        if found[3]:
            arguments["minutes"] = int(found[3])
        return Call("direct", "watch_screen", arguments)
    return None
