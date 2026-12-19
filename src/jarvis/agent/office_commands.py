"""Spoken changes to the Office file that is already open, read by rules with no model."""
import re

from ..models.types import Call
from ..tools.office import STYLES

_STYLE = "|".join(STYLES)
_DECK = r"(?:(?:this|the|my) )?(?:presentation|slides|slide deck|deck)"
_SLIDE = re.compile(r"(?:add|insert)(?: a| another)?(?: new)? slide (?:titled|called|about) (.+?)"
                    r"(?: with (?:the )?(?:points|bullets|bullet points):? (.+))?", re.I)
_RESTYLE = re.compile(
    rf"(?:change|set|switch) the (?:theme|style|design) of {_DECK} to (?P<a>{_STYLE})|"
    rf"(?:change|set|switch) {_DECK}(?: theme| style| design)? to (?:the )?(?P<b>{_STYLE})(?: style| theme)?|"
    rf"make {_DECK} (?P<c>{_STYLE})", re.I)
_HEADING = re.compile(r"(?:add|insert)(?: a)? heading(?: (?:called|saying|titled))? (.+)", re.I)
_PARAGRAPH = re.compile(r"(?:add|insert)(?: a)? paragraph(?: (?:saying|that says))? (.+)", re.I)
_FORMAT = re.compile(r"make (?:this|that|it|the selection|the selected (?:text|words?|cells?)) "
                     r"(bold|italic|italics|underlined?)", re.I)
_CELL = re.compile(r"(?:put|enter|type|write) (.+?) (?:in|into) cell ([a-z]{1,2}\d{1,5})", re.I)
_SET_CELL = re.compile(r"set cell ([a-z]{1,2}\d{1,5}) to (.+)", re.I)
_TOTAL = re.compile(r"(?:total|sum)(?: up)? column ([a-z]{1,2})", re.I)
_CHART = re.compile(r"(?:add|insert|make|draw)(?: a)? (?:column )?chart"
                    r"(?: (?:of|for|to|from) (?:this|the) (?:data|sheet|table))?", re.I)
_SLIDESHOW = re.compile(r"(?:start|begin|play|run)(?: the| my| this)? slide ?show", re.I)
_SAVE = re.compile(r"save (?:the|this|my) (document|workbook|spreadsheet|presentation)", re.I)
_SAVED_BY = {"document": "Word", "workbook": "Excel", "spreadsheet": "Excel", "presentation": "PowerPoint"}


def _unquoted(text: str) -> str:
    text = text.strip()
    return text[1:-1] if len(text) > 1 and text[0] == text[-1] and text[0] in "'\"" else text


def _call(name: str, **arguments) -> Call:
    return Call("direct", name, arguments)


_CITE = re.compile(r"cite (?:the |your |these )?(?:pictures|images|photos|sources)|"
                   r"(?:show|list|give) (?:me )?(?:the )?(?:picture|image|photo) (?:sources|credits|citations)|"
                   r"where (?:are|did) (?:the |these )?(?:pictures|images|photos) (?:from|come from)", re.I)


def match_office(text: str) -> Call | None:
    text = text.strip().rstrip(".!")
    if found := _SLIDE.fullmatch(text):
        return _call("office_add_slide", title=_unquoted(found[1]), points=_unquoted(found[2] or ""))
    if found := _RESTYLE.fullmatch(text):
        return _call("office_restyle", style=(found["a"] or found["b"] or found["c"]).lower())
    if found := _HEADING.fullmatch(text):
        return _call("office_add_text", text=_unquoted(found[1]), heading=True)
    if found := _PARAGRAPH.fullmatch(text):
        return _call("office_add_text", text=_unquoted(found[1]), heading=False)
    if found := _FORMAT.fullmatch(text):
        effect = {"italics": "italic", "underlined": "underline"}.get(found[1].lower(), found[1].lower())
        return _call("office_format", effect=effect)
    if found := _CELL.fullmatch(text):
        return _call("office_set_cell", cell=found[2].upper(), value=_unquoted(found[1]))
    if found := _SET_CELL.fullmatch(text):
        return _call("office_set_cell", cell=found[1].upper(), value=_unquoted(found[2]))
    if found := _TOTAL.fullmatch(text):
        return _call("office_total", column=found[1].upper())
    if _CITE.fullmatch(text.rstrip("?")):
        return _call("office_cite")
    if _CHART.fullmatch(text):
        return _call("office_chart")
    if _SLIDESHOW.fullmatch(text):
        return _call("office_slideshow")
    if found := _SAVE.fullmatch(text):
        return _call("office_save", app=_SAVED_BY[found[1].lower()])
    return None
