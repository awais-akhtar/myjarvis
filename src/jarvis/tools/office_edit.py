"""Changes to the Word, Excel or PowerPoint file that is already open.

Jarvis joins the running application and works on its active file. It starts nothing, closes nothing and removes
nothing; only an explicit "save" writes the file, and only to the place it already has.
"""
import contextlib
import re

from . import desktop, office

SUFFIX = re.compile(r"[-–—] (Word|Excel|PowerPoint)(?: \([^)]*\))?$")
APPS = ("Word", "Excel", "PowerPoint")
FORMATS = {"bold": "Bold", "italic": "Italic", "underline": "Underline"}
CELL = re.compile(r"[A-Z]{1,2}[1-9]\d{0,4}")
NUMBER = re.compile(r"-?\d+(?:\.\d+)?")
HEADING_STYLE, BODY_STYLE = -2, -1
TITLE_PLACEHOLDERS = {1, 3}  # title and centred title
AUTO_SHAPE, PLACEHOLDER = 1, 14
CLOSING_TITLE = "thank you"


def _running(name: str):
    """The open application, or a plain explanation that there is none."""
    import pythoncom
    pythoncom.CoInitialize()
    try:
        return office._attach(name)
    except Exception as exc:
        raise RuntimeError(f"{name} is not open") from exc


def _in_front() -> str:
    """Which Office application a command that does not name one is meant for."""
    found = SUFFIX.search(desktop.target_window().get("title", ""))
    if found:
        return found[1]
    running = []
    for name in APPS:
        with contextlib.suppress(RuntimeError):
            _running(name)
            running.append(name)
    if len(running) != 1:
        raise RuntimeError("Bring the Word, Excel or PowerPoint file you mean to the front")
    return running[0]


def _file(name: str):
    app = _running(name)
    attribute = {"Word": "ActiveDocument", "Excel": "ActiveWorkbook", "PowerPoint": "ActivePresentation"}[name]
    try:
        current = getattr(app, attribute)
    except Exception as exc:
        raise RuntimeError(f"{name} has no open file") from exc
    if current is None:
        raise RuntimeError(f"{name} has no open file")
    return app, current


def _title_of(slide) -> str:
    try:
        return str(slide.Shapes(1).TextFrame.TextRange.Text)
    except Exception:  # a slide with no text in its first shape
        return ""


def _style_of(deck) -> str:
    """The built-in style whose background the first slide already has."""
    with contextlib.suppress(Exception):
        current = deck.Slides(1).Background.Fill.ForeColor.RGB
        for name, look in office.STYLES.items():
            if office.colour(look[0]) == current:
                return name
    return "clean"


def add_slide(title: str, points: str = ""):
    """A new bulleted slide in the look of the deck, placed before a closing "Thank you" slide."""
    _, deck = _file("PowerPoint")
    count = deck.Slides.Count
    closing = count > 0 and _title_of(deck.Slides(count)).strip().casefold() == CLOSING_TITLE
    index = count if closing else count + 1
    section = {"title": title, "points": [p.strip() for p in points.split(";") if p.strip()]}
    office._content(deck, index, section, office.STYLES[_style_of(deck)])
    return {"slide": index, "verified": deck.Slides.Count == count + 1, "say": f"Added slide {index}: {title}."}


def restyle(style: str):
    """Give every slide the colours of a built-in style; the text and layout stay as they are."""
    if style not in office.STYLES:
        raise ValueError("Styles: " + ", ".join(office.STYLES))
    background, heading, body, accent = office.STYLES[style]
    _, deck = _file("PowerPoint")
    for number in range(1, deck.Slides.Count + 1):
        slide = deck.Slides(number)
        slide.FollowMasterBackground = False
        office._call(slide.Background.Fill, "Solid")
        slide.Background.Fill.ForeColor.RGB = office.colour(background)
        for position in range(1, slide.Shapes.Count + 1):
            shape = slide.Shapes(position)
            if shape.Type == AUTO_SHAPE:
                shape.Fill.ForeColor.RGB = office.colour(accent)
            elif shape.HasTextFrame:
                title = shape.Type == PLACEHOLDER and shape.PlaceholderFormat.Type in TITLE_PLACEHOLDERS
                shape.TextFrame.TextRange.Font.Color.RGB = office.colour(heading if title else body)
    return {"style": style, "verified": True, "say": f"Changed the presentation to the {style} style."}


def add_text(text: str, heading: bool = False):
    """A heading or a paragraph at the end of the open document."""
    _, document = _file("Word")
    last = document.Paragraphs(document.Paragraphs.Count).Range
    if str(last.Text).strip():  # the last paragraph is in use, so start a fresh one
        office._call(last, "InsertParagraphAfter")
        last = document.Paragraphs(document.Paragraphs.Count).Range
    last.InsertBefore(text)
    last.Style = HEADING_STYLE if heading else BODY_STYLE
    kind = "heading" if heading else "paragraph"
    written = str(document.Paragraphs(document.Paragraphs.Count).Range.Text)
    return {"added": text, "verified": text in written, "say": f"Added the {kind}."}


def format_selection(effect: str):
    """Make the selected text or cells bold, italic or underlined."""
    if effect not in FORMATS:
        raise ValueError("Formats: " + ", ".join(FORMATS))
    name = _in_front()
    app, _ = _file(name)
    try:
        font = app.ActiveWindow.Selection.TextRange.Font if name == "PowerPoint" else app.Selection.Font
        setattr(font, FORMATS[effect], 2 if (name, effect) == ("Excel", "underline") else True)
    except Exception as exc:
        raise RuntimeError(f"Select the text to change in {name} first") from exc
    return {"format": effect, "verified": bool(getattr(font, FORMATS[effect])),
            "say": f"Made the selection {effect}."}


def set_cell(cell: str, value: str):
    """Write a number or plain text into one cell of the open sheet; text is never run as a formula."""
    cell = cell.upper()
    if not CELL.fullmatch(cell):
        raise ValueError("Name a cell such as B2")
    content = (float(value) if "." in value else int(value)) if NUMBER.fullmatch(value) else value
    app, _ = _file("Excel")
    target = app.ActiveSheet.Range(cell)
    target.Value = office.safe_cell(content)
    # Excel hands whole numbers back as floats, which still compare equal; it drops the guarding apostrophe.
    return {"cell": cell, "verified": target.Value in (content, office.safe_cell(content)),
            "say": f"Put {value} in {cell}."}


def _last_row(sheet) -> int:
    used = sheet.UsedRange
    return used.Row + used.Rows.Count - 1


def total_column(column: str):
    """Add a SUM under the last number of a column, leaving row 1 as its header."""
    column = column.upper()
    if not re.fullmatch(r"[A-Z]{1,2}", column):
        raise ValueError("Name a column such as B")
    app, _ = _file("Excel")
    sheet = app.ActiveSheet
    last = _last_row(sheet)
    while last > 1 and sheet.Range(f"{column}{last}").Value is None:
        last -= 1
    if last < 2:
        raise ValueError(f"Column {column} has nothing to add up")
    if str(sheet.Range(f"{column}{last}").Formula).upper().startswith("=SUM("):
        raise ValueError(f"Column {column} already ends in a total")
    target = sheet.Range(f"{column}{last + 1}")
    target.Formula = f"=SUM({column}2:{column}{last})"
    target.Font.Bold = True
    return {"total": target.Value, "verified": str(target.Formula).upper().startswith("=SUM("),
            "say": f"The total of column {column} is {target.Value}, in {column}{last + 1}."}


def add_chart():
    """A column chart of the sheet's table, leaving out a total row."""
    app, _ = _file("Excel")
    sheet = app.ActiveSheet
    used = sheet.UsedRange
    last, width = _last_row(sheet), used.Columns.Count
    if str(sheet.Range(f"A{last}").Value).strip().casefold() == "total":
        last -= 1
    if last < 2 or width < 2:
        raise ValueError("A chart needs a header row, labels and at least one column of numbers")
    end = chr(ord("A") + min(width, 26) - 1)
    before = sheet.Shapes.Count
    shape = sheet.Shapes.AddChart2(201, 51, used.Left + used.Width + 30, used.Top, 420, 260)
    shape.Chart.SetSourceData(sheet.Range(f"A1:{end}{last}"))
    return {"verified": sheet.Shapes.Count == before + 1, "say": "Added a chart."}


def start_slideshow():
    """Play the open presentation from its first slide."""
    _, deck = _file("PowerPoint")
    if not deck.Slides.Count:
        raise ValueError("The presentation has no slides")
    office._call(deck.SlideShowSettings, "Run")
    return {"verified": True, "say": "Started the slideshow."}


def cite_pictures():
    """The sources of the open presentation's pictures, as recorded with each picture."""
    _, deck = _file("PowerPoint")
    sources = []
    for slide in range(1, deck.Slides.Count + 1):
        shapes = deck.Slides(slide).Shapes
        for number in range(1, shapes.Count + 1):
            with contextlib.suppress(Exception):
                text = str(shapes(number).AlternativeText)
                if "Wikimedia Commons" in text and text not in sources:
                    sources.append(text)
    if not sources:
        return {"sources": [], "say": "I have no recorded sources for this presentation's pictures.", "verified": True}
    said = "\n".join(f"{number}. {source}" for number, source in enumerate(sources, 1))
    return {"sources": sources, "say": "Picture sources:\n" + said, "verified": True}


def save_open(app: str = ""):
    """Save the open file where it already is. A file never saved before needs a name from the user."""
    name = app or _in_front()
    if name not in APPS:
        raise ValueError("Applications: " + ", ".join(APPS))
    _, current = _file(name)
    if not current.Path:
        raise ValueError("This file has no name yet; say 'save it as' and a file name")
    office._call(current, "Save")
    return {"saved": str(current.FullName), "verified": bool(current.Saved), "say": f"Saved {current.Name}."}
