"""Spoken changes to the Office file that is already open, read by rules with no model."""
import re

from ..models.types import Call
from ..tools.office import STYLES
from .spoken_numbers import office_digits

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


def _call(tool: str, **arguments) -> Call:
    return Call("direct", tool, arguments)


_CITE = re.compile(r"cite (?:the |your |these )?(?:pictures|images|photos|sources)|"
                   r"(?:show|list|give) (?:me )?(?:the )?(?:picture|image|photo) (?:sources|credits|citations)|"
                   r"where (?:are|did) (?:the |these )?(?:pictures|images|photos) (?:from|come from)", re.I)


def match_office(text: str) -> Call | None:
    text = text.strip().rstrip(".!")
    numeric = office_digits(text)
    if m := re.fullmatch(r"(?:save|export|convert) (?:the |my |this )?(?:word |excel |powerpoint )?"
                         r"(document|workbook|spreadsheet|presentation) (?:as|to) (.+\.pdf)", text, re.I):
        return _call("office_pdf", app=_SAVED_BY[m[1].lower()], path=m[2])
    if m := re.fullmatch(rf"(?:design|style|format|restyle|make) (?:my |this |the )?(?:word )?document "
                         rf"(?:(?:in|with|as) )?(?:the )?({_STYLE})(?: style| theme)?", text, re.I):
        return _call("office_design", style=m[1].lower())
    if m := re.fullmatch(r"move slide (\d+) to (?:position |slide )?(\d+)", numeric, re.I):
        return _call("office_slide", action="move", number=int(m[1]), position=int(m[2]))
    source = (r"(?:the |this )?(selection|selected (?:cells|data)|data|table|"
              r"(?:cells? |range )?[a-z]{1,2} *\d{1,5} *(?:to|through|:) *[a-z]{1,2} *\d{1,5})")
    kind = r"(?:(column|bar|line|pie|area|scatter) (?:chart|graph)|(table))"
    chart = re.split(r" (?:called|titled) ", text, maxsplit=1, flags=re.I)
    if m := re.fullmatch(rf"(?:make|create|add|insert|draw) (?:a |an )?{kind} (?:from|of|for) {source}",
                         office_digits(chart[0]), re.I):
        return _visual(m[1] or m[2], m[3], chart[1] if len(chart) == 2 else "")
    if m := re.fullmatch(rf"(?:turn|convert|make) {source} into (?:a |an )?{kind}", numeric, re.I):
        return _visual(m[2] or m[3], m[1], "")
    if found := re.fullmatch(r"(?:set|change) (?:the )?font size to (\d+)(?: points?)?", numeric, re.I):
        return _call("office_format", effect="size", size=int(found[1]))
    if found := re.fullmatch(r"find (.+?) in (?:word|(?:the|my|this) document)", text, re.I):
        return _call("office_find", text=_unquoted(found[1]))
    if found := re.fullmatch(r"(?:rename|retitle) slide (.+?) to (.+)", text, re.I):
        index = office_digits("slide " + found[1])[6:]
        if re.fullmatch(r"\d{1,5}", index):
            return _call("office_slide", action="retitle", number=int(index), title=_unquoted(found[2]))
    formula = re.fullmatch(r"(?:put|insert) (?:the )?(.+) (?:in|into) (?:cell )?([a-z]{1,2}) *(\d{1,5})", numeric, re.I)
    cells = re.fullmatch(
        r"(?:(?:what is|calculate|give me|find) (?:the )?)?(sum|total|average|minimum|maximum|count|select) "
        r"(?:(?:of|from|in) )?(?:cells? |range )?([a-z]{1,2}) *(\d{1,5}) *(?:to|through|:) *"
        r"([a-z]{1,2}) *(\d{1,5})(?: in excel)?\??", formula[1] if formula else numeric, re.I)
    if cells:
        operation = cells[1].lower()
        extra = {"destination": formula[2].upper() + formula[3]} if formula else {}
        return _call("office_range", operation="sum" if operation == "total" else operation, **extra,
                     start=cells[2].upper() + cells[3], end=cells[4].upper() + cells[5])
    if re.fullmatch(r"(?:list|show)(?: me)?(?: the| my)? (?:excel )?(?:worksheets|sheets)", text, re.I):
        return _call("office_sheet")
    if found := re.fullmatch(r"(?:switch|go) to (?:the )?(?:worksheet|sheet) (.+)", text, re.I):
        return _call("office_sheet", name=_unquoted(found[1]))
    if re.fullmatch(r"(?:word count|count (?:the )?words|how many (?:words|pages)(?: are there)?)"
                    r"(?: in (?:this |the |my )?(?:word )?document)?\??", text, re.I):
        return _call("office_counts")
    if found := re.fullmatch(r"(?:add|insert|create)(?: a)? table with (\d+) rows? and (\d+) columns?"
                             r"(?: in word)?", numeric, re.I):
        return _call("office_table", rows=int(found[1]), columns=int(found[2]))
    if found := re.fullmatch(r"(go to|show|read|duplicate) slide (?:number )?(\d+)(?: in powerpoint)?", numeric, re.I):
        action = found[1].lower()
        return _call("office_slide", action="show" if action == "go to" else action, number=int(found[2]))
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


def _visual(kind, source, title):
    addresses = re.findall(r"[a-z]{1,2} *\d+", source, re.I)
    cells = ":".join(addresses).replace(" ", "").upper()
    if source.lower().startswith("select"):
        cells = "selection"
    return _call("office_chart", kind=kind.lower(), source=cells, title=_unquoted(title or ""))
