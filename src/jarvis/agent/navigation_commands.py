"""Spoken moving around: Start, drives, folders, back and scrolling."""
import re

from ..models.types import Call

# Moving around changes nothing, so "Allow routine controls" lets these run by voice with no click.
NAVIGATION_TOOLS = {"open_place", "open_item", "go_back", "go_up", "scroll", "system_key"}
_OPEN = r"(?:open|go (?:to|on|into|inside)|show)"
_COMPUTER = re.compile(rf"{_OPEN} (?:(?:my|the|this) )?(?:computer|pc|file explorer|explorer)", re.I)
_DRIVE = re.compile(rf"{_OPEN} (?:(?:my|the) )?(?:(?:drive ([a-z]))|(?:([a-z]) ?:? ?drive))", re.I)
_ITEM = re.compile(rf"{_OPEN} (?:(?:the )?folder (?:called |named )?(.+?)|(?:the )?(.+?) folder)", re.I)
_SELECTED = re.compile(r"(?:open|go (?:into|inside)) (?:this|that|the selected|it)(?: (?:folder|file|item|one))?", re.I)
_NEW_FOLDER = re.compile(r"(?:create |make |add )?(?:a )?new folder(?: (?:called|named) (.+))?|"
                         r"(?:create|make) (?:a )?folder (?:called|named) (.+?) here", re.I)
_SCROLL = re.compile(r"(?:scroll )?(up|down|left|right)(?: (a (?:little|bit)|more|a lot))?", re.I)
_SIMPLE = (
    (re.compile(r"(?:go )?back|go back (?:a|one) (?:folder|page)|back (?:on|to) the folder", re.I), "go_back", {}),
    (re.compile(r"go up(?: (?:a|one) folder)?|parent folder|up one (?:level|folder)", re.I), "go_up", {}),
    (re.compile(r"(?:press|click|open|hit|show)(?: the)? (?:start|windows)(?: (?:button|menu|key))?", re.I),
     "system_key", {"key": "start"}),
    (re.compile(r"(?:show|open) (?:the )?task view|show (?:all )?open windows", re.I), "system_key",
     {"key": "task view"}),
)
_AMOUNTS = {"a little": 1, "a bit": 1, "more": 5, "a lot": 12, "": 4}


def match_navigation(text: str) -> Call | None:
    for pattern, tool, arguments in _SIMPLE:
        if pattern.fullmatch(text):
            return Call("direct", tool, dict(arguments))
    if found := _SCROLL.fullmatch(text):
        return Call("direct", "scroll", {"direction": found[1].lower(), "notches": _AMOUNTS[(found[2] or "").lower()]})
    if _COMPUTER.fullmatch(text):
        return Call("direct", "open_place", {"place": "computer"})
    if found := _DRIVE.fullmatch(text):
        return Call("direct", "open_place", {"place": (found[1] or found[2]).upper()})
    if _SELECTED.fullmatch(text):
        return Call("direct", "open_item", {})
    if found := _NEW_FOLDER.fullmatch(text):
        name = found[1] or found[2]
        return Call("direct", "new_folder", {"name": name.strip("'\"")} if name else {})
    if found := _ITEM.fullmatch(text):
        name = (found[1] or found[2]).strip("'\"")
        if re.sub(r"^(?:my|the) ", "", name.lower()) not in {"a", "new", "downloads", "documents", "desktop",
                                                             "pictures", "music", "videos"}:
            return Call("direct", "open_item", {"name": name})
    return None
