"""Reading documents the user names, in memory and read-only.

Plain text, Word, PowerPoint and Excel files are opened as the zip archives of XML that they are. Nothing is
executed: macros, links, embedded objects and external references are never followed, and the text is data.
PDF text extraction uses the document text layer.
"""
import contextlib
import csv
import io
import re
import zipfile
from pathlib import Path
from xml.etree import ElementTree

MAX_FILE_BYTES = 25_000_000
MAX_PART_BYTES = 20_000_000
MAX_RESULT_CHARS = 20_000
SAY_CHARS = 1_500
MAX_MATCHES = 10
CONTEXT_CHARS = 60
PLAIN = {".txt", ".md", ".csv", ".json"}
ZIPPED = {".docx", ".pptx", ".xlsx"}
MADE_FOLDERS = ("documents", "presentations")
HOME_FOLDERS = ("Documents", "Desktop", "Downloads")
CELL = re.compile(r"[A-Z]{1,3}[1-9]\d{0,6}")
_NAMESPACE = re.compile(r"\{[^}]*\}")
_DOCTYPE = re.compile(rb"<!(?:DOCTYPE|ENTITY)", re.I)  # entity tricks are refused rather than expanded


def _tag(element) -> str:
    return _NAMESPACE.sub("", element.tag)


def _xml(archive: zipfile.ZipFile, name: str):
    info = archive.getinfo(name)
    if info.file_size > MAX_PART_BYTES:
        raise ValueError("That document is too large to read here")
    data = archive.read(name)
    if _DOCTYPE.search(data[:4096]):
        raise ValueError("That document uses XML features I do not read")
    try:
        return ElementTree.fromstring(data)
    except ElementTree.ParseError as exc:
        raise ValueError("That document is damaged or not what its name says") from exc


def _runs(element) -> str:
    return "".join(e.text or "" for e in element.iter() if _tag(e) == "t")


class FileReader:
    def __init__(self, workspace):
        self.files = workspace

    def _locate(self, path: str) -> Path:
        """The file named: inside the workspace, or in Documents, Desktop or Downloads."""
        name = path.strip().strip("'\"")
        if not name:
            raise ValueError("Say which file")
        with_workspace = None
        with contextlib.suppress(ValueError):  # outside the workspace: Documents, Desktop and Downloads come next
            with_workspace = self.files.resolve(name)
        if with_workspace is not None and with_workspace.is_file():
            return self._checked(with_workspace)
        for made in MADE_FOLDERS:  # the files Jarvis built itself are saved here
            with contextlib.suppress(ValueError):
                candidate = self.files.resolve(f"{made}/{name}")
                if candidate.is_file():
                    return self._checked(candidate)
        home = Path.home()
        for folder in HOME_FOLDERS:
            root = (home / folder).resolve()
            candidate = (root / name).resolve() if not Path(name).is_absolute() else Path(name).resolve()
            if candidate.is_relative_to(root) and candidate.is_file():
                return self._checked(candidate)
        if with_workspace is not None and (found := self.files.unique_document(name)):
            return self._checked(found)
        raise ValueError(f"I cannot find {name} in the workspace, Documents, Desktop or Downloads")

    @staticmethod
    def _checked(path: Path) -> Path:
        suffix = path.suffix.lower()
        if suffix not in PLAIN | ZIPPED | {".pdf"}:
            raise ValueError(f"I read {', '.join(sorted(PLAIN | ZIPPED))} files, not {suffix or 'this kind'}")
        if path.stat().st_size > MAX_FILE_BYTES:
            raise ValueError("That file is too large to read here")
        return path

    # ----- extraction -------------------------------------------------------------------------------------------

    @staticmethod
    def _pages(path: Path) -> list[str]:
        """The file's text, one entry per slide or sheet; a plain or Word file is a single entry."""
        suffix = path.suffix.lower()
        if suffix in PLAIN:
            return [path.read_bytes().decode("utf-8", "replace")]
        if suffix == ".pdf":
            from .pdf import load_pdf
            return [page.extract_text() or "" for page in load_pdf(path).pages]
        with zipfile.ZipFile(path) as archive:
            if suffix == ".docx":
                body = _xml(archive, "word/document.xml")
                return ["\n".join(_runs(p) for p in body.iter() if _tag(p) == "p")]
            if suffix == ".pptx":
                slides = sorted((n for n in archive.namelist() if re.fullmatch(r"ppt/slides/slide\d+\.xml", n)),
                                key=lambda n: int(re.findall(r"\d+", n)[0]))
                return ["\n".join(_runs(p) for p in _xml(archive, n).iter() if _tag(p) == "p") for n in slides]
            return [FileReader._sheet_text(archive, name) for name, _ in FileReader._sheets(archive)]

    @staticmethod
    def _shared(archive) -> list[str]:
        if "xl/sharedStrings.xml" not in archive.namelist():
            return []
        return [_runs(si) for si in _xml(archive, "xl/sharedStrings.xml") if _tag(si) == "si"]

    @staticmethod
    def _sheets(archive) -> list[tuple[str, str]]:
        """(part name, sheet title) for each sheet in workbook order."""
        book = _xml(archive, "xl/workbook.xml")
        links = {r.get("Id"): r.get("Target") for r in _xml(archive, "xl/_rels/workbook.xml.rels")}
        found = []
        for sheet in (e for e in book.iter() if _tag(e) == "sheet"):
            target = next((v for k, v in sheet.attrib.items() if k.endswith("}id")), None)
            part = links.get(target, "")
            part = part.lstrip("/") if part.startswith("/") else "xl/" + part
            if part in archive.namelist():
                found.append((part, sheet.get("name", "")))
        return found

    @staticmethod
    def _value(cell, shared) -> str:
        kind = cell.get("t")
        if kind == "inlineStr":
            return _runs(cell)
        raw = next((e.text or "" for e in cell if _tag(e) == "v"), "")
        if kind == "s":
            return shared[int(raw)] if raw.isdigit() and int(raw) < len(shared) else ""
        return raw

    @staticmethod
    def _sheet_text(archive, part: str) -> str:
        shared, lines = FileReader._shared(archive), []
        for row in (e for e in _xml(archive, part).iter() if _tag(e) == "row"):
            values = [FileReader._value(c, shared) for c in row if _tag(c) == "c"]
            if any(values):
                lines.append("\t".join(values))
        return "\n".join(lines)

    # ----- tools ------------------------------------------------------------------------------------------------

    def read_text(self, path: str, page: int = 0):
        """The text of a file, or of one slide or sheet when ``page`` is given (counting from 1)."""
        located = self._locate(path)
        pages = self._pages(located)
        if page:
            if not 1 <= page <= len(pages):
                raise ValueError(f"{located.name} has {len(pages)} {self._unit(located)}s, not {page}")
            text = pages[page - 1]
        else:
            text = "\n\n".join(pages)
        words = len(text.split())
        shown = text[:MAX_RESULT_CHARS]
        say = text[:SAY_CHARS].strip() or f"{located.name} has no readable text."
        return {"file": located.name, "pages": len(pages), "words": words, "text": shown, "say": say,
                "truncated": len(text) > MAX_RESULT_CHARS, "verified": True}

    @staticmethod
    def _unit(path: Path) -> str:
        return {".pptx": "slide", ".xlsx": "sheet"}.get(path.suffix.lower(), "page")

    def count_words(self, path: str):
        found = self.read_text(path)
        return {"words": found["words"], "say": f"{found['file']} has {found['words']} words.", "verified": True}

    def cell(self, path: str, cell: str, sheet: str = ""):
        """The value of one cell of an Excel file. Formulas give the last value Excel stored for them."""
        located = self._locate(path)
        reference = cell.strip().upper()
        if located.suffix.lower() != ".xlsx":
            if located.suffix.lower() == ".csv":
                return self._csv_cell(located, reference)
            raise ValueError("Cells can be read from .xlsx and .csv files")
        if not CELL.fullmatch(reference):
            raise ValueError("Say a cell such as B7")
        with zipfile.ZipFile(located) as archive:
            sheets = self._sheets(archive)
            chosen = [s for s in sheets if not sheet or s[1].casefold() == sheet.strip().casefold()]
            if not chosen:
                raise ValueError(f"There is no sheet called {sheet}; the sheets are {', '.join(n for _, n in sheets)}")
            part, title = chosen[0]
            shared = self._shared(archive)
            for item in (e for e in _xml(archive, part).iter() if _tag(e) == "c" and e.get("r") == reference):
                value = self._value(item, shared)
                return {"cell": reference, "sheet": title, "value": value,
                        "say": f"{reference} on {title} is {value}." if value else f"{reference} on {title} is empty.",
                        "verified": True}
        return {"cell": reference, "sheet": title, "value": "", "say": f"{reference} on {title} is empty.",
                "verified": True}

    @staticmethod
    def _csv_cell(path: Path, reference: str):
        if not CELL.fullmatch(reference):
            raise ValueError("Say a cell such as B7")
        letters, number = re.fullmatch(r"([A-Z]+)(\d+)", reference).groups()
        column = sum((ord(c) - 64) * 26 ** i for i, c in enumerate(reversed(letters))) - 1
        rows = list(csv.reader(io.StringIO(path.read_bytes().decode("utf-8", "replace"))))
        row = rows[int(number) - 1] if int(number) <= len(rows) else []
        value = row[column] if column < len(row) else ""
        return {"cell": reference, "value": value, "say": f"{reference} is {value}." if value else
                f"{reference} is empty.", "verified": True}

    def find_in_file(self, path: str, text: str):
        """Where a word or phrase appears, with a little of the text around each place."""
        needle = text.strip()
        if not needle:
            raise ValueError("Say what to find")
        located = self._locate(path)
        unit, matches = self._unit(located), []
        for number, content in enumerate(self._pages(located), 1):
            flat = " ".join(content.split())
            for hit in re.finditer(re.escape(needle), flat, re.I):
                start = max(0, hit.start() - CONTEXT_CHARS)
                snippet = flat[start:hit.end() + CONTEXT_CHARS]
                matches.append({"where": f"{unit} {number}", "context": snippet})
                if len(matches) >= MAX_MATCHES:
                    break
            if len(matches) >= MAX_MATCHES:
                break
        if not matches:
            return {"count": 0, "say": f"I do not find '{needle}' in {located.name}.", "verified": True}
        lines = [f"{m['where']}: ...{m['context']}..." for m in matches[:5]]
        return {"count": len(matches), "matches": matches, "verified": True,
                "say": f"Found '{needle}' {len(matches)} time(s) in {located.name}.\n" + "\n".join(lines)}
