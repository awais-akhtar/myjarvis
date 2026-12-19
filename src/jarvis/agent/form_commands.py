"""Spoken requests about saved details, filling forms and sorting Downloads."""
import re

from ..models.types import Call
from ..tools.forms import ALIASES

_LABELS = "|".join(sorted((re.escape(a) for names in ALIASES.values() for a in names), key=len, reverse=True))
# A label that is a known detail, or that names something forbidden so it is refused instead of misheard as a note.
_SAVE = re.compile(rf"(?:save|remember|store|set) my ((?:{_LABELS})|[\w' -]*(?:password|pin|card|cvv|passport|birth|"
                   rf"bank|iban|ssn|security)[\w' -]*) (?:as|is|to) (.+)", re.I)
_FORGET = re.compile(rf"(?:forget|delete|remove|clear) my (?:saved )?((?:{_LABELS})(?: details?)?|"
                     r"(?:saved )?(?:details|information)|everything)", re.I)
_LIST = re.compile(r"(?:what|which) (?:details|information|info) (?:do you have|have you) saved|"
                   r"what (?:details|information) (?:are|is) saved|list my (?:saved )?details", re.I)
_SHOW = re.compile(r"show (?:me )?my (?:saved )?(?:details|information|info)", re.I)
_FILL = re.compile(r"(?:fill|complete)(?: in| out)? (?:this|the|that) form(?: in)?"
                   r"(?: (?:from|with|using) my (?:saved )?(?:details|information|info))?", re.I)
_FILL_YES = re.compile(r"(?:yes|ok(?:ay)?|go ahead and),? (?:fill|type)(?: in)? (?:it|the form|this form|them)"
                       r"(?: in)?(?: now)?|confirm (?:the )?(?:form|filling)|fill it(?: in)?", re.I)
_SORT = re.compile(r"(?:sort|tidy(?: up)?|clean up|organi[sz]e) my downloads(?: folder)?(?: by (?:type|kind))?", re.I)
_SORT_YES = re.compile(r"(?:yes,? |go ahead and |ok(?:ay)?,? )(?:sort|tidy(?: up)?|clean up|organi[sz]e)"
                       r"(?: my)? downloads(?: folder)?|do the sort|yes,? sort(?: them)?", re.I)
_UNDO_SORT = re.compile(r"undo (?:the |my )?(?:sort|sorting)(?: of my downloads)?|put (?:my )?downloads back", re.I)


def match_forms(text: str) -> Call | None:
    text = text.strip().rstrip(".!?")
    if found := _SAVE.fullmatch(text):
        return Call("direct", "save_detail", {"field": found[1].strip().lower(), "value": found[2].strip()})
    if found := _FORGET.fullmatch(text):
        label = re.sub(r" details?$", "", found[1].strip().lower())
        return Call("direct", "forget_detail", {"field": "all" if "detail" in found[1].lower() or label in {
            "saved", "information", "everything", "saved information"} else label})
    if _SHOW.fullmatch(text):
        return Call("direct", "list_details", {"show": True})
    if _LIST.fullmatch(text):
        return Call("direct", "list_details", {"show": False})
    if _FILL_YES.fullmatch(text):
        return Call("direct", "fill_form", {"handle": 0, "confirm": True})
    if _FILL.fullmatch(text):
        return Call("direct", "fill_form", {"handle": 0, "confirm": False})
    if _UNDO_SORT.fullmatch(text):
        return Call("direct", "undo_sort", {})
    if _SORT_YES.fullmatch(text):
        return Call("direct", "sort_downloads", {"confirm": True})
    if _SORT.fullmatch(text):
        return Call("direct", "sort_downloads", {"confirm": False})
    return None

