"""Spoken commands for working inside pages of the separate test browser, read by rules.

Every phrase must name the mode ("the page", "the test browser" or "the browser window you opened") so that it
never competes with the commands for the user's own browser in ``browser_commands``.
"""
import re

from ..models.types import Call

_SCOPE = r"(?:on|in|of|from) (?:this |the )?page|(?:in|on|of) the test browser|in the browser window you opened"
_TRAILING_SCOPE = re.compile(rf"\s+(?:{_SCOPE})$", re.I)
_PAGE_WORD = re.compile(r"\bpage (field|link|button|tab|checkbox|option)\b", re.I)
_LEADING = re.compile(r"^(?:please |jarvis |can you |could you )+", re.I)
_ORDINAL = r"(?:(first|second|third|fourth|last|\d{1,2}(?:st|nd|rd|th)?) )?"

_OPEN = re.compile(r"(?:open|go to|load|visit) (?:the (?:website|site|address) )?(\S+) "
                   r"(?:in|on) (?:the )?(?:test browser|browser window you opened)", re.I)
_CLOSE_BROWSER = re.compile(r"(?:close|quit|shut|end|stop) (?:down )?the test browser|"
                            r"close the browser window you opened", re.I)
_SCROLL = re.compile(r"scroll (?:the |this )?page (up|down|to the top|to the bottom)", re.I)
_READ = re.compile(r"(?:read|tell me|what(?:'s| is) on|what does) (?:this|the) page(?: (?:say|aloud))?", re.I)
_INFO = re.compile(r"what page (?:is this|am i on)|which page is (?:open|this)", re.I)

# Patterns that need the scope words to be present somewhere in the sentence (see ``_scoped``).
_LINKS = re.compile(r"(?:what|which|list|show)(?: me)?(?: are| is)?(?: the| all)? links?(?: are)?", re.I)
_BUTTONS = re.compile(r"(?:what|which|list|show)(?: me)?(?: are| is)?(?: the| all)? buttons?(?: are)?", re.I)
_FIELDS = re.compile(r"(?:what|which|list|show)(?: me)?(?: are| is)?(?: the| all)? (?:fields?|form fields?)(?: are)?",
                     re.I)
_CLICK = re.compile(rf"(?:click|press|tap|open) (?:on )?(?:the )?{_ORDINAL}(?:link|button|tab|menu|item)? ?(.+)", re.I)
_TYPE = re.compile(r"(?:type|enter|write|fill in) (.+?) (?:in|into) (?:the )?(?:field|box|input)"
                   r"(?: called| named)? (.+)", re.I)
_SELECT = re.compile(r"(?:select|choose|pick) (.+?) (?:in|from) (?:the )?(?:(?:dropdown|field|list) )?(.+)", re.I)
_CHECK = re.compile(r"(?:tick|check|tick off) (?:the )?(?:checkbox |box )?(.+)", re.I)
_FIND = re.compile(r"(?:find|search for|look for) (.+)", re.I)
_WAIT = re.compile(r"wait (?:for|until) (.+?) (?:appears?|shows?(?: up)?)", re.I)
_PRESS = re.compile(r"press (?:the )?(?:key )?(enter|escape|tab|space|page ?down|page ?up|"
                    r"arrow (?:up|down|left|right))", re.I)
_NEXT_TAB = re.compile(r"(?:next|forward) tab", re.I)
_PREVIOUS_TAB = re.compile(r"(?:previous|last|prior) tab|tab before", re.I)
_TAB_NUMBER = re.compile(r"(?:go|switch) to tab (?:number )?(\d{1,2})", re.I)
_NEW_TAB = re.compile(r"(?:open )?(?:a )?new tab(?: (?:with|for|at|to) (\S+))?", re.I)
_CLOSE_TAB = re.compile(r"close (?:this |the |current )tab", re.I)
_BACK = re.compile(r"go back|back a page|previous page", re.I)
_FORWARD = re.compile(r"go forward|forward a page|next page", re.I)

_SCROLLS = {"up": "up", "down": "down", "to the top": "top", "to the bottom": "bottom"}


def _scoped(text: str) -> tuple[str, bool]:
    """Strip a trailing scope phrase or a 'page ' qualifier; report whether the sentence named the mode."""
    stripped = _TRAILING_SCOPE.sub("", text)
    qualified = _PAGE_WORD.sub(r"\1", stripped)
    return qualified, qualified != text


def _call(name: str, **args) -> Call:
    return Call("direct", name, args)


def _scoped_command(text: str) -> Call | None:
    if found := _TYPE.fullmatch(text):
        return _call("page_type", label=found[2].strip(), text=found[1].strip())
    if found := _SELECT.fullmatch(text):
        return _call("page_select", label=found[2].strip(), option=found[1].strip())
    if found := _WAIT.fullmatch(text):
        return _call("page_wait", text=found[1].strip(), seconds=10)
    if found := _PRESS.fullmatch(text):
        return _call("page_press", key=found[1].title().replace(" ", ""))
    if _LINKS.fullmatch(text):
        return _call("page_links")
    if _BUTTONS.fullmatch(text):
        return _call("page_buttons")
    if _FIELDS.fullmatch(text):
        return _call("page_fields")
    if _NEXT_TAB.fullmatch(text):
        return _call("page_switch_tab", n=0)
    if _PREVIOUS_TAB.fullmatch(text):
        return _call("page_switch_tab", n=-1)
    if found := _TAB_NUMBER.fullmatch(text):
        return _call("page_switch_tab", n=int(found[1]))
    if _CLOSE_TAB.fullmatch(text):
        return _call("page_close_tab")
    if found := _NEW_TAB.fullmatch(text):
        return _call("page_new_tab", url=found[1] or "")
    if _BACK.fullmatch(text):
        return _call("page_back")
    if _FORWARD.fullmatch(text):
        return _call("page_forward")
    if found := _CHECK.fullmatch(text):
        return _call("page_check", label=found[1].strip())
    if found := _FIND.fullmatch(text):
        return _call("page_find", text=found[1].strip().strip("\"'"))
    if found := _CLICK.fullmatch(text):
        return _call("page_click", text=found[2].strip().strip("\"'"), which=(found[1] or "").lower())
    return None


def match_page(text: str) -> Call | None:
    text = _LEADING.sub("", re.sub(r"[.?!]+$", "", text.strip()))
    if found := _OPEN.fullmatch(text):
        return _call("page_open", url=found[1])
    if _CLOSE_BROWSER.fullmatch(text):
        return _call("page_close")
    if found := _SCROLL.fullmatch(text):
        return _call("page_scroll", direction=_SCROLLS[found[1].lower()])
    if _INFO.fullmatch(text):
        return _call("page_info")
    if _READ.fullmatch(text):
        return _call("page_read", max_chars=1500)
    remainder, named = _scoped(text)
    return _scoped_command(remainder) if named else None
