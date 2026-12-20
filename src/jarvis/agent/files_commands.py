"""Spoken requests for the file skills. Every pattern must match the whole sentence."""
import re

from ..models.types import Call

_ROOT = r"(?:downloads|desktop|documents|pictures)"
# A named folder ("my downloads") or one inside it ("the invoices folder in documents"). Two groups or one.
_PLACE = (rf"(?:(?:my |the )?({_ROOT})(?: folder)?|(?:my |the )?([\w][\w -]{{0,40}}?) folder"
          rf"(?: (?:in|on) (?:my |the )?({_ROOT}))?)")
_IN = rf"(?: (?:in|on|under) {_PLACE})?"
_MY = r"(?:my |the )?"


def _place(found) -> str:
    """The folder argument from the three _PLACE groups, which are always a pattern's last three."""
    root, sub, parent = found.groups()[-3:]
    if root:
        return root.lower()
    if sub:
        return f"{parent.lower()}/{sub}" if parent else sub
    return ""


def _folder_args(found) -> dict:
    place = _place(found)
    return {"folder": place} if place else {}


def _large(found) -> dict:
    args = _folder_args(found)
    if found[1]:
        args["min_mb"] = int(found[1]) * (1024 if found[2].lower().startswith("g") else 1)
    return args


def _recent(found) -> dict:
    args = _folder_args(found)
    days = 1 if found[1] in ("today", "since yesterday") else 7 if found[1] == "this week" else None
    if found[2]:
        days = int(found[2])
    if days:
        args["days"] = days
    return args


_RULES = (
    (rf"(?:find|show|list)(?: me)? {_MY}(?:large|big|huge|largest|biggest) files{_IN}", "find_large_files",
     lambda f: _folder_args(f)),
    (rf"(?:find|show|list)(?: me)? files (?:bigger|larger) than (\d{{1,5}}) ?(mb|megabytes?|gb|gigabytes?){_IN}",
     "find_large_files", _large),
    (rf"(?:what are|which are) {_MY}(?:largest|biggest) files{_IN}", "find_large_files", _folder_args),
    (rf"(?:find|show|list|check for)(?: me)? {_MY}duplicate(?:d)? (?:files|photos){_IN}", "find_duplicate_files",
     _folder_args),
    (rf"(?:find|show|list)(?: me)? {_MY}(?:recent|recently (?:changed|modified|edited)) files"
     rf"(?: (?:from )?(today|since yesterday|this week|(?:in |from )?the last (\d{{1,3}}) days))?{_IN}",
     "recent_files", None),
    (rf"(?:what|which) files (?:have )?(?:changed|did i (?:change|edit))(?: recently)?"
     rf"(?: (today|since yesterday|this week|in the last (\d{{1,3}}) days))?{_IN}", "recent_files", None),
    (rf"(?:give me |show(?: me)? )?(?:a )?folder size report(?: (?:for|of) {_PLACE})?", "folder_sizes", _folder_args),
    (rf"(?:how big are {_MY}folders|(?:what(?:'s| is)) (?:taking up|using)(?: all)?(?: the| my)? space"
     rf"(?: (?:in|on) {_PLACE})?)", "folder_sizes", _folder_args),
    (rf"(?:zip|compress)(?: up)? {_MY}(?:newest|latest|last|most recent) (\d{{1,3}}) files"
     rf"(?: (?:in|from|on) {_PLACE})?", "zip_files",
     lambda f: {"newest": int(f[1]), **_folder_args(f)}),
    (rf"(?:zip|compress)(?: up)? {_PLACE}", "zip_files", _folder_args),
    (rf"(?:unzip|extract|unpack) {_MY}(?:(?:latest|newest|last|most recent) )?(?:zip(?: file)?|archive|download)",
     "unzip_file", lambda f: {"name": "latest"}),
    (rf"(?:unzip|extract|unpack) {_MY}([\w][\w .()-]{{0,60}}?)(?:\.zip| zip(?: file)?| archive)"
     rf"(?: (?:in|from) {_PLACE})?", "unzip_file",
     lambda f: {"name": f[1], **_folder_args(f)}),
    (rf"(?:organi[sz]e|sort|tidy(?: up)?|clean up) {_MY}desktop(?: files)?(?: by (?:type|kind))?",
     "organise_desktop", lambda f: {"confirm": False}),
    (rf"(?:yes,? |ok(?:ay)?,? |go ahead and )(?:organi[sz]e|sort|tidy(?: up)?|clean up) {_MY}desktop|"
     r"do the desktop organi[sz]e", "organise_desktop", lambda f: {"confirm": True}),
    (rf"undo {_MY}desktop (?:organi[sz]e|organi[sz]ing|sort|tidy|clean ?up)|"
     r"undo the organi[sz]ing of my desktop|put my desktop (?:files )?back", "undo_organise_desktop",
     lambda f: {}),
    (rf"(?:back ?up|make a backup of) {_PLACE}", "backup_folder", _folder_args),
)
_COMPILED = [(re.compile(pattern, re.I), tool, build or _recent) for pattern, tool, build in _RULES]


def match_files(text: str) -> Call | None:
    text = " ".join(text.split()).rstrip(".!?")
    for pattern, tool, build in _COMPILED:
        if found := pattern.fullmatch(text):
            return Call("direct", tool, build(found))
    return None
