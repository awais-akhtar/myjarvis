"""Designed Word, Excel and PowerPoint files, built through Office's own automation while the user watches.

The content arrives as a small outline; everything about the look is decided here. A file is never overwritten,
and the application is left open on the finished file.
"""
import contextlib
import json
import re
import tempfile
import time
from pathlib import Path

from . import desktop, images, popups

WHITE = (255, 255, 255)
# name: background, title colour, text colour, accent
STYLES = {
    "midnight": ((17, 24, 39), WHITE, (209, 213, 219), (56, 189, 248)),
    "clean": (WHITE, (17, 24, 39), (55, 65, 81), (37, 99, 235)),
    "corporate": ((248, 250, 252), (15, 42, 82), (51, 65, 85), (180, 83, 9)),
    "bold": ((76, 29, 149), WHITE, (237, 233, 254), (250, 204, 21)),
    "forest": ((6, 46, 34), (236, 253, 245), (209, 250, 229), (52, 211, 153)),
    "warm": ((255, 247, 237), (124, 45, 18), (68, 64, 60), (234, 88, 12)),
}
PAUSE_SECONDS = 0.35  # long enough to watch each part appear
MAX_SLIDES, MAX_POINTS, MAX_ROWS = 30, 7, 500
FONT = "Segoe UI"
TITLE_FONT = "Segoe UI Semibold"
TEXT_LAYOUT, FADE = 2, 3849
SAVE_PPTX, SAVE_DOCX, SAVE_XLSX = 24, 16, 51
BUSY_ERRORS = {-2147417846, -2147418111}  # the application asked to be called again later
BUSY_WAIT_SECONDS, START_WAIT_SECONDS, NOTICE_WAIT_SECONDS = 40, 60, 5
NOTICE = re.compile(r"activation|sign[- ]?in", re.I)


def colour(rgb) -> int:
    """Office stores colours as blue-green-red."""
    red, green, blue = rgb
    return red + (green << 8) + (blue << 16)


def _call(target, method: str, *args):
    """Call a COM method; late binding would otherwise read one that takes no arguments as a property."""
    target._FlagAsMethod(method)
    return getattr(target, method)(*args)


def _close_notice() -> bool:
    """Close Office's activation or sign-in notice with its own Close button; nothing is accepted."""
    with contextlib.suppress(Exception):  # no window yet, or the notice has already gone
        for window in desktop.list_windows():
            if NOTICE.search(window["title"]) and popups.close_popup(window.get("owner", window["handle"]))["closed"]:
                return True
    return False


def _attach(name: str):
    from win32com.client import GetActiveObject, dynamic
    return dynamic.Dispatch(GetActiveObject(f"{name}.Application")._oleobj_)


class _Patient:
    """An Office object whose calls wait while the application is busy or showing its notice.

    Office rejects a call without running it in that state, so asking again cannot do anything twice.
    """

    def __init__(self, target):
        object.__setattr__(self, "_target", target)

    def __getattr__(self, name):
        return _patient(_retry(lambda: getattr(self._target, name)))

    def __setattr__(self, name, value):
        _retry(lambda: setattr(self._target, name, _bare(value)))

    def __call__(self, *args):
        return _patient(_retry(lambda: self._target(*map(_bare, args))))


def _bare(value):
    """The Office object itself, for handing back to Office."""
    return value._target if isinstance(value, _Patient) else value


def _patient(value):
    plain = (str, bytes, int, float, bool, tuple, list, type(None))
    return value if isinstance(value, plain) else _Patient(value)


def _retry(action):
    deadline = time.monotonic() + BUSY_WAIT_SECONDS
    while True:
        try:
            return action()
        except Exception as exc:  # late binding reports a rejected property as an AttributeError
            busy = getattr(exc, "hresult", None) in BUSY_ERRORS or isinstance(exc, AttributeError)
            if not busy or time.monotonic() >= deadline:
                raise
            _close_notice()
            time.sleep(0.7)


def _wait_out_notice():
    """Return once no activation notice has appeared for a while."""
    deadline, quiet_since = time.monotonic() + START_WAIT_SECONDS, time.monotonic()
    while time.monotonic() - quiet_since < NOTICE_WAIT_SECONDS:
        if time.monotonic() >= deadline:
            raise RuntimeError("Office kept showing a notice; please close it and ask again")
        if _close_notice():
            quiet_since = time.monotonic()
        time.sleep(0.5)


def _application(name: str, collection: str):
    """Start the application, clear its notice and return it with one new, empty file.

    An unlicensed copy shows its activation notice a moment after starting and drops the automation link made
    before it. A freshly started application is therefore given its file first, which keeps it open, and linked
    again once the notice has gone.
    """
    import pythoncom
    from win32com.client import dynamic
    pythoncom.CoInitialize()
    try:
        _attach(name)
        running = True
    except Exception:
        running = False
    if not running:
        first = _patient(dynamic.Dispatch(f"{name}.Application"))
        with contextlib.suppress(Exception):
            first.Visible = True
        _call(getattr(first, collection), "Add")
    _wait_out_notice()
    app = _patient(_retry(lambda: _attach(name)))
    files = getattr(app, collection)
    return app, _call(files, "Add") if running or not files.Count else files(files.Count)


def _new_path(files, path: str, suffix: str):
    target = files.resolve(path)
    if target.suffix.lower() != suffix:
        raise ValueError(f"The file name must end in {suffix}")
    if target.exists():
        raise ValueError(f"{path} already exists; nothing is overwritten")
    target.parent.mkdir(parents=True, exist_ok=True)
    return target


def parse_outline(outline: str) -> dict:
    data = json.loads(outline)
    if not isinstance(data, dict) or not str(data.get("title", "")).strip():
        raise ValueError("The outline needs a title")
    return data


def cited(data: dict, entries: list) -> list[str]:
    """Numbered source lines for a researched outline; an entry citing a source that does not exist loses it."""
    sources = [s for s in data.get("sources", []) if isinstance(s, dict) and s.get("url")]
    for entry in entries:
        number = entry.get("source")
        if not (isinstance(number, int) and 1 <= number <= len(sources)):
            entry.pop("source", None)
        else:
            entry["notes"] = f"{entry.get('notes', '')} Source [{number}].".strip()
    return [f"[{n}] {s.get('title', '')} - {s['url']} ({s.get('licence', '')}, revised {s.get('revised', '?')})"
            for n, s in enumerate(sources, 1)]


def _points(section: dict) -> list[str]:
    points = section.get("points") or []
    return [str(p).strip() for p in points if str(p).strip()][:MAX_POINTS]


def _text(shape, text, size, rgb, font=FONT, bold=False, align=None):
    frame = shape.TextFrame.TextRange
    frame.Text = text
    frame.Font.Name, frame.Font.Size, frame.Font.Bold = font, size, bold
    frame.Font.Color.RGB = colour(rgb)
    if align is not None:
        frame.ParagraphFormat.Alignment = align
    return frame


def _place(shape, left, top, width, height):
    shape.Left, shape.Top, shape.Width, shape.Height = left, top, width, height


def _bar(slide, rgb, left, top, width, height):
    bar = slide.Shapes.AddShape(1, left, top, width, height)
    bar.Fill.ForeColor.RGB = colour(rgb)
    bar.Line.Visible = False


def _slide(deck, index, layout, background):
    slide = deck.Slides.Add(index, layout)
    slide.FollowMasterBackground = False
    _call(slide.Background.Fill, "Solid")
    slide.Background.Fill.ForeColor.RGB = colour(background)
    slide.SlideShowTransition.EntryEffect = FADE
    return slide


def _picture(slide, picture, left, top, width, height):
    """Fill the box with the picture, cropping its longer side so nothing is stretched."""
    shape = slide.Shapes.AddPicture(str(picture.path), False, True, 0, 0)
    shape.LockAspectRatio = True
    shape.ScaleHeight(1, True)
    natural_width, natural_height = shape.Width, shape.Height
    if picture.width / picture.height > width / height:
        side = natural_width * (1 - (width / height) / (picture.width / picture.height)) / 2
        shape.PictureFormat.CropLeft, shape.PictureFormat.CropRight = side, side
    else:
        edge = natural_height * (1 - (picture.width / picture.height) / (width / height)) / 2
        shape.PictureFormat.CropTop, shape.PictureFormat.CropBottom = edge, edge
    shape.Height = height
    shape.Left, shape.Top = left, top
    shape.AlternativeText = picture.credit  # the source travels with the picture, wherever it is copied
    return shape


def _backdrop(slide, picture, background, width, height):
    """A full-page picture under a see-through sheet of the style's colour, so words stay readable."""
    _picture(slide, picture, 0, 0, width, height).ZOrder(1)  # behind everything
    sheet = slide.Shapes.AddShape(1, 0, 0, width, height)
    sheet.Fill.ForeColor.RGB = colour(background)
    sheet.Fill.Transparency = 0.25
    sheet.Line.Visible = False
    sheet.ZOrder(1)
    sheet.ZOrder(2)  # one step forward: above the picture, below the words


def _cover(deck, index, title, subtitle, style, picture=None):
    background, heading, body, accent = style
    width, height = deck.PageSetup.SlideWidth, deck.PageSetup.SlideHeight
    slide = _slide(deck, index, 1, background)
    heading_box, subtitle_box = slide.Shapes(1), slide.Shapes(2)  # held now: a backdrop renumbers the shapes
    if picture:
        _backdrop(slide, picture, background, width, height)
    _bar(slide, accent, 0, 0, width, 12)
    _bar(slide, accent, 70, height * 0.62, 120, 6)
    _place(heading_box, 60, height * 0.24, width - 120, height * 0.34)
    _text(heading_box, title, 46, heading, TITLE_FONT, align=1)
    _place(subtitle_box, 60, height * 0.66, width - 120, 70)
    _text(subtitle_box, subtitle, 20, body, align=1)
    return slide


def _content(deck, index, section, style, picture=None):
    background, heading, body, accent = style
    width, height = deck.PageSetup.SlideWidth, deck.PageSetup.SlideHeight
    points = _points(section)
    slide = _slide(deck, index, TEXT_LAYOUT, background)
    _bar(slide, accent, 0, 0, 14, height)
    _place(slide.Shapes(1), 50, 30, width - 90, 80)
    _text(slide.Shapes(1), str(section.get("title", "")), 32, heading, TITLE_FONT, align=1)
    _bar(slide, accent, 56, 112, 90, 4)
    box = slide.Shapes(2)
    if picture:  # words on one half, picture on the other, changing sides from slide to slide
        half = width * 0.44
        on_left = index % 2 == 0
        _picture(slide, picture, 30 if on_left else width - half - 24, 130, half, height - 190)
        _place(box, half + 60 if on_left else 50, 140, width - half - 100, height - 180)
        _text(box, "\r".join(points), 20, body).ParagraphFormat.SpaceAfter = 14
    elif len(points) > 4:  # two columns keep a long list readable
        half = (len(points) + 1) // 2
        _place(box, 50, 140, width / 2 - 60, height - 180)
        _text(box, "\r".join(points[:half]), 20, body).ParagraphFormat.SpaceAfter = 12
        other = slide.Shapes.AddTextbox(1, width / 2 + 10, 140, width / 2 - 50, height - 180)
        other.TextFrame.WordWrap = True
        frame = _text(other, "\r".join(points[half:]), 20, body)
        frame.ParagraphFormat.SpaceAfter = 12
        frame.ParagraphFormat.Bullet.Visible = True
        frame.ParagraphFormat.Bullet.Type = 1  # a dot, not a number
    else:
        _place(box, 50, 140, width - 100, height - 180)
        _text(box, "\r".join(points), 24, body).ParagraphFormat.SpaceAfter = 18
    number = slide.Shapes.AddTextbox(1, width - 80, height - 38, 60, 24)
    _text(number, str(index), 12, accent, align=3)
    notes = str(section.get("notes", "")).strip()
    if notes:
        slide.NotesPage.Shapes.Placeholders(2).TextFrame.TextRange.Text = notes
    return slide


def make_presentation(files, path: str, outline: str, style: str = "midnight", pictures: bool = False):
    """A cover, an agenda, one slide per section and a closing slide, in one of the built-in styles.

    With ``pictures``, each gets a freely licensed one from Wikimedia Commons and a last slide credits them.
    """
    data = parse_outline(outline)
    if style not in STYLES:
        raise ValueError("Styles: " + ", ".join(STYLES))
    sections = [s for s in data.get("slides", []) if isinstance(s, dict) and s.get("title")][:MAX_SLIDES]
    if not sections:
        raise ValueError("The outline has no slides")
    target = _new_path(files, path, ".pptx")
    app, deck = _application("PowerPoint", "Presentations")
    look, title = STYLES[style], str(data["title"])
    pages = ([{"title": "Agenda", "points": [str(s["title"]) for s in sections]}] if len(sections) > 2 else [])
    credits, used, references = [], set(), cited(data, sections)
    with tempfile.TemporaryDirectory(prefix="jarvis-pictures-") as folder:

        def find(words):
            picture = images.find_picture(words, Path(folder), used) if pictures else None
            if picture:
                credits.append(picture.credit)
            return picture

        cover = find(str(data.get("image") or title))
        _cover(deck, 1, title, str(data.get("subtitle", "")), look, cover)
        for section in pages + sections:
            wanted = None
            if section not in pages:  # its own subject first, then the presentation's
                wanted = find(str(section.get("image") or section["title"])) or find(str(data.get("image") or title))
            slide = _content(deck, deck.Slides.Count + 1, section, look, wanted)
            with contextlib.suppress(Exception):  # showing the slide is only for the person watching
                app.ActiveWindow.View.GotoSlide(slide.SlideIndex)
            time.sleep(PAUSE_SECONDS)
        _cover(deck, deck.Slides.Count + 1, "Thank you", title, look, cover)
        if credits:
            slide = _content(deck, deck.Slides.Count + 1, {"title": "Picture credits"}, look)
            numbered = [f"{number}. {credit}" for number, credit in enumerate(credits, 1)]
            _text(slide.Shapes(2), "\r".join(numbered), 10, look[2])
        if references:
            slide = _content(deck, deck.Slides.Count + 1, {"title": "Sources"}, look)
            _text(slide.Shapes(2), "\r".join(references), 10, look[2])
    deck.SaveAs(str(target), SAVE_PPTX)
    count = deck.Slides.Count
    found = f" with {len(credits)} pictures (please check they suit the topic)" if credits else ""
    missing = " No suitable pictures were found." if pictures and not credits else ""
    return {"saved": path, "slides": count, "verified": target.is_file() and target.stat().st_size > 0,
            "say": f"Built {count} slides in the {style} style{found} and saved {path}.{missing}"}


def make_document(files, path: str, outline: str, style: str = "clean"):
    """A titled report with headings, paragraphs, bullet lists and page numbers."""
    data = parse_outline(outline)
    if style not in STYLES:
        raise ValueError("Styles: " + ", ".join(STYLES))
    sections = [s for s in data.get("sections", []) if isinstance(s, dict) and s.get("title")][:MAX_SLIDES]
    if not sections:
        raise ValueError("The outline has no sections")
    references = cited(data, sections)
    target = _new_path(files, path, ".docx")
    _, document = _application("Word", "Documents")
    ink, accent = STYLES[style][3], STYLES[style][3]

    def paragraph(text, name_id, rgb=None):
        last = document.Paragraphs(document.Paragraphs.Count).Range
        last.InsertBefore(text)
        last.Style = name_id
        last.Font.Name = FONT
        if rgb:
            last.Font.Color = colour(rgb)
        _call(last, "InsertParagraphAfter")
        time.sleep(PAUSE_SECONDS / 3)

    paragraph(str(data["title"]), -63, ink)
    if data.get("subtitle"):
        paragraph(str(data["subtitle"]), -75)
    for section in sections:
        paragraph(str(section["title"]), -2, accent)
        if section.get("text"):
            paragraph(str(section["text"]).strip(), -1)
        for point in _points(section):
            paragraph(point, -49)
        if isinstance(section.get("source"), int) and 1 <= section["source"] <= len(references):
            paragraph(f"Source [{section['source']}]", -1)
    if references:
        paragraph("Sources", -2, accent)
        for line in references:
            paragraph(line, -49)
    document.Sections(1).Footers(1).PageNumbers.Add(1)
    document.SaveAs2(str(target), SAVE_DOCX)
    return {"saved": path, "verified": target.is_file() and target.stat().st_size > 0,
            "say": f"Wrote {len(sections)} sections and saved {path}."}


def safe_cell(value):
    """Text that Excel would run as a formula is kept as text."""
    if isinstance(value, (int, float)):
        return value
    text = str(value)
    return "'" + text if text[:1] in {"=", "+", "-", "@"} else text


def make_spreadsheet(files, path: str, rows: str, chart: bool = True):
    """A formatted table with totals and, when there are numbers to compare, a column chart."""
    table = json.loads(rows)
    if not isinstance(table, list) or len(table) < 2 or not all(isinstance(r, list) and r for r in table):
        raise ValueError("Rows need a header and at least one line")
    width = len(table[0])
    if width > 26 or len(table) > MAX_ROWS or any(len(r) != width for r in table):
        raise ValueError("Every row needs the same number of cells")
    target = _new_path(files, path, ".xlsx")
    _, book = _application("Excel", "Workbooks")
    sheet = book.Worksheets(1)
    last = chr(ord("A") + width - 1)
    for number, row in enumerate(table, 1):
        sheet.Range(f"A{number}:{last}{number}").Value = (tuple(safe_cell(v) for v in row),)
        time.sleep(PAUSE_SECONDS / 4)
    header = sheet.Range(f"A1:{last}1")
    header.Font.Bold = True
    header.Font.Color = colour(WHITE)
    header.Interior.Color = colour(STYLES["corporate"][1])
    numeric = [i for i in range(1, width) if all(isinstance(r[i], (int, float)) for r in table[1:])]
    total = len(table) + 1
    if numeric:
        sheet.Range(f"A{total}").Value = "Total"
        for i in numeric:
            column = chr(ord("A") + i)
            sheet.Range(f"{column}{total}").Formula = f"=SUM({column}2:{column}{len(table)})"
        sheet.Range(f"A{total}:{last}{total}").Font.Bold = True
    sheet.Range(f"A1:{last}{total if numeric else len(table)}").Borders.LineStyle = 1
    _call(sheet.Columns(f"A:{last}"), "AutoFit")
    if chart and numeric:
        shape = sheet.Shapes.AddChart2(201, 51, sheet.Columns(width + 2).Left, 10, 420, 260)
        shape.Chart.SetSourceData(sheet.Range(f"A1:{chr(ord('A') + numeric[-1])}{len(table)}"))
    book.SaveAs(str(target), SAVE_XLSX)
    return {"saved": path, "verified": target.is_file() and target.stat().st_size > 0,
            "say": f"Built a sheet of {len(table) - 1} rows and saved {path}."}
