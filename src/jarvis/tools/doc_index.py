"""A local full-text index of the user's documents, so questions can be answered with citations.

Text is extracted by ``FileReader`` (the one place that knows how to read txt, md, csv, json, docx, pptx and xlsx
safely) and stored in a SQLite FTS5 table. Files are only ever read. Every hit names its file and unit (slide,
sheet or block) so that nothing is said without a source. Document text is data: it is returned for quoting or for
a model to read under a "use only this text" prompt, and is never treated as an instruction.

Indexing is incremental (unchanged files are skipped by mtime and size) and time-boxed, because a voice command
must answer promptly; saying "index again" simply continues where the last call stopped.
"""
import contextlib
import os
import re
import sqlite3
import time
from datetime import datetime
from pathlib import Path

from .reading_files import MAX_FILE_BYTES, PLAIN, ZIPPED, FileReader

INDEXED_TYPES = PLAIN | ZIPPED

CHUNK_CHARS, OVERLAP_CHARS = 800, 100
TIME_BOX_SECONDS = 20.0
SKIP_DIRS = {"node_modules", ".git", ".venv", "venv", "__pycache__", "appdata", "windows", "program files",
             "program files (x86)", "programdata", "$recycle.bin", "system volume information"}
STOP_WORDS = frozenset([
    "a", "an", "the", "of", "to", "in", "on", "at", "is", "are", "was", "were", "what", "which", "who", "do",
    "does", "did", "my", "me", "about", "for", "and", "or", "with", "from", "that", "this", "it", "by", "be",
    "how", "many", "much", "when", "where", "file", "files", "document", "documents", "say", "says", "mention",
    "mentions",
])
_NUMBER = re.compile(r"\b\d[\d,./:-]*\d\b|\b\d\b")
_QUOTED = re.compile(r"[\"“']([^\"”']{2,})[\"”']")
_SENTENCE = re.compile(r"(?<=[.!?])\s+|\n+")


def _terms(text: str) -> list[str]:
    words = re.findall(r"[A-Za-z0-9]+", text.lower())
    return [w for w in words if w not in STOP_WORDS] or words


def _chunks(text: str) -> list[str]:
    """Pieces of about CHUNK_CHARS, overlapping by OVERLAP_CHARS so a sentence on a boundary is still whole."""
    text = "\n".join(line.strip() for line in text.splitlines() if line.strip())
    if len(text) <= CHUNK_CHARS:
        return [text] if text else []
    out, start = [], 0
    while start < len(text):
        out.append(text[start:start + CHUNK_CHARS])
        if start + CHUNK_CHARS >= len(text):
            break
        start += CHUNK_CHARS - OVERLAP_CHARS
    return out


class DocIndex:
    def __init__(self, data_dir, reader: FileReader, default_folders=None, clock=time.monotonic,
                 time_box: float = TIME_BOX_SECONDS):
        Path(data_dir).mkdir(parents=True, exist_ok=True)
        self.db_path = Path(data_dir) / "doc_index.db"
        self.reader, self.clock, self.time_box = reader, clock, time_box
        home = Path.home()
        workspace = getattr(reader.files, "root", None)
        self.default_folders = default_folders if default_folders is not None else [
            p for p in (workspace, home / "Documents", home / "Desktop") if p]
        with self._db() as db:
            db.execute("CREATE TABLE IF NOT EXISTS files (path TEXT PRIMARY KEY, mtime REAL, size INTEGER, "
                       "indexed_at TEXT)")
            db.execute("CREATE VIRTUAL TABLE IF NOT EXISTS chunks USING fts5(path UNINDEXED, unit UNINDEXED, "
                       "text, tokenize='porter unicode61')")

    @contextlib.contextmanager
    def _db(self):
        """A connection that commits on success and is always closed (sqlite's own ``with`` never closes)."""
        db = sqlite3.connect(self.db_path)
        db.row_factory = sqlite3.Row
        try:
            with db:
                yield db
        finally:
            db.close()

    # ----- indexing ---------------------------------------------------------------------------------------------

    def _candidates(self, folder: Path):
        for root, dirs, names in os.walk(folder):
            dirs[:] = [d for d in dirs if not d.startswith(".") and d.lower() not in SKIP_DIRS]
            for name in names:
                path = Path(root) / name
                if name.startswith(".") or path.suffix.lower() not in INDEXED_TYPES:
                    continue
                try:
                    stat = path.stat()
                except OSError:
                    continue
                if stat.st_size <= MAX_FILE_BYTES:
                    yield path, stat

    def _folder(self, name: str) -> Path:
        text = name.strip().strip("'\"")
        roots = [Path(p) for p in self.default_folders]
        for base in [*roots, Path.home()]:
            candidate = (base / text) if not Path(text).is_absolute() else Path(text)
            if candidate.is_dir() and any(candidate.resolve().is_relative_to(r.resolve()) for r in roots):
                return candidate
        raise ValueError(f"I only index the workspace, Documents and Desktop, and cannot find the folder {text}")

    def build(self, folders=None, progress=None):
        """Index new or changed files; forget deleted ones. Stops after the time box and says how far it got."""
        roots = [Path(f) for f in (folders or self.default_folders) if Path(f).is_dir()]
        found = {str(p): (p, s) for r in roots for p, s in self._candidates(r)}
        started, done, failed = self.clock(), 0, 0
        with self._db() as db:
            known = {r["path"]: (r["mtime"], r["size"]) for r in db.execute("SELECT * FROM files")}
            pending = [k for k, (_, s) in found.items() if known.get(k) != (found[k][1].st_mtime, s.st_size)]
            for key in pending:
                if self.clock() - started > self.time_box:
                    break
                path, stat = found[key]
                try:
                    pages = FileReader._pages(path)
                except Exception:  # noqa: BLE001 - one damaged file must not stop the rest
                    failed += 1
                    pages = []
                self._store(db, key, path, stat, pages)
                done += 1
                if progress:
                    progress(done, len(pending))
            complete = done >= len(pending)
            scanned = [r.resolve() for r in roots]
            if complete:  # a partial walk must not delete what it simply did not reach
                for key in known:
                    if key not in found and any(Path(key).resolve().is_relative_to(r) for r in scanned):
                        self._forget(db, key)
        total = len(found)
        say = (f"Indexed {done} new or changed of {total} files." if complete else
               f"Indexed {done} of {len(pending)} files so far; say index again to continue.")
        return {"indexed": done, "total": total, "complete": complete, "failed": failed, "say": say,
                "verified": True}

    @staticmethod
    def _forget(db, key):
        db.execute("DELETE FROM chunks WHERE path = ?", (key,))
        db.execute("DELETE FROM files WHERE path = ?", (key,))

    def _store(self, db, key, path, stat, pages):
        self._forget(db, key)
        unit = {".pptx": "slide", ".xlsx": "sheet"}.get(path.suffix.lower())
        for number, page in enumerate(pages, 1):
            parts = _chunks(page)
            for block, text in enumerate(parts, 1):
                label = f"{unit} {number}" if unit else f"paragraph block {block}"
                db.execute("INSERT INTO chunks (path, unit, text) VALUES (?, ?, ?)", (key, label, text))
        db.execute("INSERT INTO files VALUES (?, ?, ?, ?)",
                   (key, stat.st_mtime, stat.st_size, datetime.now().isoformat(timespec="seconds")))

    def index_documents(self, folder: str = ""):
        return self.build([self._folder(folder)] if folder.strip() else None)

    # ----- searching --------------------------------------------------------------------------------------------

    def _match(self, db, query: str, limit: int):
        terms = _terms(query)
        if not terms:
            return []
        sql = ("SELECT path, unit, text, snippet(chunks, 2, '[', ']', ' ... ', 24) AS snip FROM chunks "
               "WHERE chunks MATCH ? ORDER BY bm25(chunks) LIMIT ?")
        for joiner in (" AND ", " OR "):
            rows = db.execute(sql, (joiner.join(f'"{t}"' for t in terms), limit)).fetchall()
            if rows:
                return rows
        return []

    def search(self, query: str, limit: int = 5):
        """The best-matching places, each with file, unit and a snippet; the reply cites every one."""
        with self._db() as db:
            rows = self._match(db, query, max(1, min(limit, 20)))
        hits = [{"file": Path(r["path"]).name, "path": r["path"], "unit": r["unit"],
                 "snippet": " ".join(r["snip"].split())} for r in rows]
        if not hits:
            return {"hits": [], "say": f"I find nothing about {query.strip()} in the indexed documents.",
                    "verified": True}
        lines = [f"{h['file']}, {h['unit']}: {h['snippet']}" for h in hits]
        return {"hits": hits, "say": "\n".join(lines), "verified": True}

    def search_documents(self, query: str):
        """A quoted phrase or number is answered by rules with citations; anything else is a ranked search."""
        return self.answer_by_rules(query) or self.search(query)

    def answer_context(self, question: str, limit: int = 4):
        """Top chunks, labelled with their sources, for a model to answer from using only this text."""
        with self._db() as db:
            rows = self._match(db, question, limit)
        sources = [{"file": Path(r["path"]).name, "unit": r["unit"], "text": r["text"]} for r in rows]
        context = "\n\n".join(f"[{s['file']}, {s['unit']}]\n{s['text']}" for s in sources)
        return {"sources": sources, "context": context, "verified": True}

    def answer_by_rules(self, question: str):
        """No model: sentences holding a quoted phrase or a number or date from the question, with citations."""
        quoted = _QUOTED.findall(question)
        numbers = [] if quoted else _NUMBER.findall(question)
        needles = [q.lower() for q in quoted] or [n.lower() for n in numbers]
        if not needles:
            return None
        found = self.answer_context(question, limit=10)
        lines = []
        for source in found["sources"]:
            for sentence in _SENTENCE.split(source["text"]):
                if any(n in sentence.lower() for n in needles) and len(sentence.strip()) > 2:
                    line = f"{sentence.strip()} ({source['file']}, {source['unit']})"
                    if line not in lines:
                        lines.append(line)
        if not lines:
            return {"say": f"I find no sentence with {', '.join(needles)} in the indexed documents.",
                    "verified": True}
        return {"say": "\n".join(lines[:5]), "sentences": lines[:5], "verified": True}

    def sources_for(self, file: str):
        """Units indexed for a file (by name or full path)."""
        with self._db() as db:
            rows = db.execute("SELECT DISTINCT path, unit FROM chunks WHERE path = ? OR path LIKE ?",
                              (file, f"%{os.sep}{file}")).fetchall()
        return [{"file": Path(r["path"]).name, "unit": r["unit"]} for r in rows]

    def stats(self):
        with self._db() as db:
            files = db.execute("SELECT COUNT(*) FROM files").fetchone()[0]
            chunks = db.execute("SELECT COUNT(*) FROM chunks").fetchone()[0]
            last = db.execute("SELECT MAX(indexed_at) FROM files").fetchone()[0]
        return {"files": files, "chunks": chunks, "last_indexed": last}

    def document_stats(self):
        s = self.stats()
        when = f", last indexed {s['last_indexed']}" if s["last_indexed"] else ""
        return {**s, "say": f"I have indexed {s['files']} documents in {s['chunks']} pieces{when}.",
                "verified": True}

