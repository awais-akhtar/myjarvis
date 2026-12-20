"""Spoken window commands: "minimize this application", "maximize Chrome", "snap it left"."""
import re

from ..models.types import Call

_THING = r"(?:window|application|app|program|screen)"
_THIS = rf"(?:it|this|that|this one|(?:this|that|the|the current) {_THING})"
# Words that name something other than a window, and so belong to other commands.
_NOT_A_WINDOW = re.compile(r"\b(?:tab|tabs|popup|pop-up|dialog|box|timer|alarm|layout|browser you|test browser"
                           r"|everything|all)\b", re.I)
_STATE = re.compile(rf"(minimi[sz]e|maximi[sz]e|restore|close)(?: (?:{_THIS}|(?:the )?(.+?)(?: {_THING})?))?", re.I)
_FULL = re.compile(rf"(?:make {_THIS} |go )?full ?screen", re.I)
_SNAP = re.compile(rf"(?:snap|move|put) (?:{_THIS} )?(?:to |on )?(?:the )?(left|right)(?: side| half)?", re.I)
_FOCUS = re.compile(rf"(?:switch to|go to the|bring up) (?:the )?(.+?) {_THING}|switch to (?!the next)(.+)", re.I)
_ALL = re.compile(r"minimi[sz]e (?:everything|all(?: (?:the )?windows)?)", re.I)


def _call(action: str, name: str = "") -> Call:
    return Call("direct", "window_state", {"action": action, "name": name})


def match_window(text: str) -> Call | None:
    text = re.sub(r"^(?:can|could|would|will) you |^please |\s+please$|[.?!]+$", "", text.strip(), flags=re.I)
    if _ALL.fullmatch(text):
        return Call("direct", "show_desktop", {})
    if text.casefold() in {"hide yourself", "show yourself"}:
        return _call("minimize" if text.casefold().startswith("hide") else "restore", "jarvis")
    if _FULL.fullmatch(text):
        return _call("maximize")
    if found := _SNAP.fullmatch(text):
        return _call(found[1].lower())
    if found := _STATE.fullmatch(text):
        action = found[1].lower().replace("mise", "mize")
        name = (found[2] or "").strip()
        if _NOT_A_WINDOW.search(name or ""):
            return None
        return _call(action, "" if name.casefold() in {"window", "application", "app", "program"} else name)
    if (found := _FOCUS.fullmatch(text)) and not _NOT_A_WINDOW.search(text):
        return _call("focus", (found[1] or found[2]).strip())
    return None
