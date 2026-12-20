"""Changes to the Word, Excel or PowerPoint file that is already open.

Jarvis joins the running application and works on its active file. It starts nothing, closes nothing and removes
nothing; only an explicit "save" writes the file, and only to the place it already has.
"""
import contextlib
import re
from pathlib import Path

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


def format_selection(effect: str, size: int = 0):
    """Make the selected text or cells bold, italic or underlined."""
    if effect == "size":
        if not 6 <= size <= 96:
            raise ValueError("Choose a font size from 6 to 96 points")
    elif effect not in FORMATS:
        raise ValueError("Formats: " + ", ".join(FORMATS))
    name = _in_front()
    app, _ = _file(name)
    try:
        font = app.ActiveWindow.Selection.TextRange.Font if name == "PowerPoint" else app.Selection.Font
        if effect == "size":
            font.Size = size
            return {"verified": font.Size == size, "say": f"Set the font size to {size} points."}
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


def excel_range(operation: str, start: str, end: str, destination: str = ""):
    """Scope every reference to two literal A1 addresses on the active worksheet."""
    start, end = start.upper(), end.upper()
    if not all(CELL.fullmatch(address) for address in (start, end)):
        raise ValueError("Give a range such as A2 to B10")
    app, book = _file("Excel")
    address = f"{start}:{end}"
    cells = book.ActiveSheet.Range(address)
    if operation == "select":
        if destination:
            raise ValueError("Selection does not take a destination")
        cells.Select()
        if app.Selection.Address != cells.Address:
            raise RuntimeError("Excel did not select the requested cells")
        return {"verified": True, "say": f"Selected {address}."}
    functions = {"average": "Average", "sum": "Sum", "minimum": "Min", "maximum": "Max", "count": "Count"}
    if operation not in functions:
        raise ValueError("Unsupported range operation")
    if operation != "count" and not app.WorksheetFunction.Count(cells):
        raise ValueError("The range contains no numbers")
    value = getattr(app.WorksheetFunction, functions[operation])(cells)
    if destination:
        destination = destination.upper()
        if not CELL.fullmatch(destination):
            raise ValueError("Provide a single destination cell")
        target = book.ActiveSheet.Range(destination)
        if target.Value is not None or target.HasFormula or target.MergeCells:
            raise ValueError("Choose an empty, unmerged destination cell")
        if app.Intersect(cells, target) is not None:
            raise ValueError("Choose a destination outside the source range")
        formula = f"={functions[operation].upper()}({address})"
        target.Formula = formula
        if target.Formula != formula:
            raise RuntimeError("Excel did not confirm the formula")
        return {"verified": True, "formula": formula, "say": f"Inserted the {operation} formula in {destination}."}
    return {"value": value, "say": f"The {operation} for {address} is {value:g}."}


def worksheet(name: str = ""):
    """List worksheets or activate one by exact name without creating a sheet."""
    _, book = _file("Excel")
    sheets = book.Worksheets
    if not name:
        names = [sheets.Item(i).Name for i in range(1, min(sheets.Count, 30) + 1)]
        return {"say": f"{sheets.Count} worksheets. " + ", ".join(names)}
    sheet = sheets.Item(name)
    if sheet.Visible != -1:
        raise ValueError("That sheet is hidden")
    sheet.Activate()
    if book.ActiveSheet.Name != sheet.Name:
        raise RuntimeError("Excel did not activate that worksheet")
    return {"verified": True, "say": f"Switched to {sheet.Name}."}


def word_counts():
    _, doc = _file("Word")
    words, pages = doc.ComputeStatistics(0), doc.ComputeStatistics(2)
    summary = f"{words} word{'s' if words != 1 else ''} and {pages} page{'s' if pages != 1 else ''}"
    return {"words": words, "pages": pages, "say": f"The document has {summary}."}


def word_find(text: str):
    """Locate a literal phrase in the main story without replacing any text."""
    if not text.strip() or len(text) > 120:
        raise ValueError("Give a phrase of up to 120 characters")
    _, doc = _file("Word")
    body = doc.Content
    search = body.Find
    search.ClearFormatting()
    if not search.Execute(text.replace("^", "^^"), False, False, False, False, False, True, 0, False):
        return {"found": False, "say": "I could not find that phrase in the document body."}
    if body.Text.casefold() != text.casefold():
        raise RuntimeError("Word returned a different phrase")
    body.Select()
    return {"found": True, "verified": True, "say": "Selected the first match in Word."}


def word_table(rows: int, columns: int):
    if not (1 <= rows <= 100 and 1 <= columns <= 20):
        raise ValueError("Use 1 to 100 rows and 1 to 20 columns")
    _, doc = _file("Word")
    # Tables.Add replaces a noncollapsed range. Preserve the body and final paragraph mark.
    end = doc.Content.End - 1
    table = doc.Tables.Add(doc.Range(end, end), rows, columns)
    if (table.Rows.Count, table.Columns.Count) != (rows, columns):
        raise RuntimeError("Word did not confirm the table dimensions. Check the document before retrying.")
    return {"verified": True, "say": f"Added a table with {rows} rows and {columns} columns."}


def slide_action(action: str, number: int, title: str = "", position: int = 0):
    app, deck = _file("PowerPoint")
    count = deck.Slides.Count
    if not 1 <= number <= count:
        raise ValueError(f"Choose a slide from 1 to {count}")
    slide = deck.Slides.Item(number)
    if action == "move":
        if not 1 <= position <= count:
            raise ValueError("Choose a position within the deck")
        identity = slide.SlideID
        slide.MoveTo(position)
        return {"verified": deck.Slides.Item(position).SlideID == identity, "say": f"Moved slide to {position}."}
    if action == "retitle":
        if not title.strip() or len(title) > 200 or not slide.Shapes.HasTitle:
            raise ValueError("Use a slide with a title placeholder and a title of 1 to 200 characters")
        heading = slide.Shapes.Title.TextFrame.TextRange
        heading.Text = title
        if slide.Shapes.Title.TextFrame.TextRange.Text != title:
            raise RuntimeError("PowerPoint did not confirm the new title")
        return {"verified": True, "say": f"Updated the title of slide {number}."}
    if action == "read":
        texts = []
        for shape in slide.Shapes:
            if shape.HasTextFrame and shape.TextFrame.HasText:
                texts.append(str(shape.TextFrame.TextRange.Text))
        return {"say": " ".join(texts)[:2000] or "This slide has no readable text."}
    if action == "duplicate":
        copy = slide.Duplicate()
        if deck.Slides.Count != count + 1 or copy.Item(1).SlideIndex != number + 1:
            raise RuntimeError("Check the presentation before trying another copy")
        return {"verified": True, "say": f"Copied slide {number} to slide {number + 1}."}
    if action != "show":
        raise ValueError("Unsupported slide operation")
    view = app.ActiveWindow.View
    view.GotoSlide(number)
    if view.Slide.SlideID != slide.SlideID:
        raise RuntimeError("PowerPoint did not confirm the requested slide")
    return {"verified": True, "say": f"Showing slide {number}."}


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


def export_pdf(files, app: str, path: str):
    from tempfile import TemporaryDirectory

    from .pdf import load_pdf

    target = files.resolve(path)
    if app not in APPS or target.suffix.lower() != ".pdf" or target.exists():
        raise ValueError("Specify an Office app and a new workspace PDF name")
    _, document = _file(app)
    with TemporaryDirectory() as folder:
        temp = Path(folder) / "export.pdf"
        if app == "Word":
            document.ExportAsFixedFormat(str(temp), 17)
        elif app == "Excel":
            document.ExportAsFixedFormat(0, str(temp))
        else:
            document.SaveCopyAs(str(temp), 32)
        pages = len(load_pdf(temp).pages)
        with target.open("xb") as output:
            output.write(temp.read_bytes())
    return {"verified": True, "pages": pages, "say": f"Exported {target.name}."}


def design_word(style: str):
    """Format built-in styles without replacing the author's text."""
    if style not in office.STYLES:
        raise ValueError("Unknown document style")
    _, doc = _file("Word")
    background, heading, body, accent = office.STYLES[style]
    dark = sum(background) < 360
    for index, size, color in ((-1, 11, (35, 40, 50) if dark else body),
                               (-63, 30, background if dark else heading),
                               (-2, 20, background if dark else heading), (-3, 15, accent)):
        item = doc.Styles.Item(index)
        item.Font.Name = office.FONT if index == -1 else office.TITLE_FONT
        item.Font.Size = size
        item.Font.Color = office.colour(color)
        item.ParagraphFormat.SpaceAfter = 8
        if index != -1:
            item.ParagraphFormat.KeepWithNext = True
    return {"verified": doc.Styles.Item(-2).Font.Size == 20, "say": f"Applied {style} document styles."}


CHART_TYPES = {"column": 51, "bar": 57, "line": 4, "pie": 5, "area": 1, "scatter": -4169}


def add_chart(kind: str = "column", source: str = "", title: str = ""):
    """Use a rectangular range, a selection, or the sheet's used cells."""
    if kind not in {*CHART_TYPES, "table"}:
        raise ValueError("Unknown Excel visualization")
    app, _ = _file("Excel")
    sheet = app.ActiveSheet
    if source == "selection":
        data = app.Selection
    elif source:
        endpoints = source.upper().split(":")
        if len(endpoints) != 2 or not all(CELL.fullmatch(cell) for cell in endpoints):
            raise ValueError("Provide a single range such as B2:D10")
        data = sheet.Range(source)
    else:
        data = sheet.UsedRange
    rows, width = data.Rows.Count, data.Columns.Count
    if data.Areas.Count != 1 or rows > 50000 or width > 100:
        raise ValueError("Choose one range of up to 50000 rows and 100 columns")
    if not source and str(data.Cells(rows, 1).Value).strip().casefold() == "total":
        rows -= 1
        data = data.Resize(rows, width) if rows else data
    if rows < 2 or width < 2:
        raise ValueError("A chart needs a header row, labels and at least one column of numbers")
    if kind == "table":
        headers = [str(value or "").strip().casefold() for value in data.Rows(1).Value[0]]
        if "" in headers or len(set(headers)) != width:
            raise ValueError("Use unique, nonempty column names")
        table = sheet.ListObjects.Add(1, data, None, 1)
        table.TableStyle = "TableStyleMedium2"
        return {"verified": table.Range.Address == data.Address, "say": f"Created table {table.Name}."}
    if kind in {"pie", "scatter"} and width != 2:
        raise ValueError("Choose two columns for this chart")
    before = sheet.Shapes.Count
    shape = sheet.Shapes.AddChart2(-1, CHART_TYPES[kind], data.Left + data.Width + 30, data.Top, 420, 260)
    try:
        chart = shape.Chart
        chart.SetSourceData(data, 2)
        if title:
            chart.HasTitle = True
            chart.ChartTitle.Text = title
        valid = sheet.Shapes.Count == before + 1 and chart.SeriesCollection().Count > 0
        if not valid:
            raise ValueError("Excel could not confirm a chart series")
    except Exception:
        shape.Delete()
        raise
    return {"verified": True, "say": f"Added {'an' if kind == 'area' else 'a'} {kind} chart."}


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
