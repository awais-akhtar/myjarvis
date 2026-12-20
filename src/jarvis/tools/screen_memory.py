"""Opt-in, searchable memory of what was on screen, kept as text only and never as pictures.

While the user has switched it on, a daemon thread reads the words of the active window from Windows'
accessibility tree (the same fast reader the clicking tools use), removes anything that looks like a secret and
stores the rest in a local SQLite full-text index. Nothing leaves the machine. It exists so that "when did I see that
error message?" has an answer, which a screenshot archive could give only by keeping far more than is needed.

Why the rules are what they are:
* It is off after every start. Remembering a screen is a decision the user makes, not a default.
* Windows whose title holds a sensitive word (banking, password managers, private browsing, VPNs...) are skipped
  whole, and password fields are dropped even in other windows.
* Obvious secrets are redacted before storage, because a search index would make a stray card number easy to find.
* Rows expire after a week and the file is held under a size cap, so a forgotten setting cannot grow without limit.
* Identical consecutive screens are stored once, so an idle machine adds nothing.
"""
import contextlib
import hashlib
import json
import re
import sqlite3
import threading
import time
from pathlib import Path

DEFAULT_EXCLUSIONS = ("password", "bank", "banking", "wallet", "login", "sign in", "1password", "bitwarden",
                      "keepass", "private", "incognito", "inprivate", "vpn", "paypal", "tax")
TEXT_KINDS = {"Text", "ListItem", "Button", "Edit", "Hyperlink", "MenuItem", "TabItem", "TreeItem", "CheckBox",
              "RadioButton", "ComboBox", "SplitButton"}
OWN_WINDOW = "jarvis"
MAX_CHARS = 4000
MAX_HITS = 5
PURGE_EVERY = 3600
SNIPPET_WORDS = 14

_EMAIL = re.compile(r"[\w.+-]+@[\w-]+(?:\.[\w-]+)+")
_CARD = re.compile(r"(?<!\d)(?:\d[ -]?){12,18}\d(?!\d)")
_KEY = re.compile(r"\bsk-[A-Za-z0-9_-]{16,}|\bAKIA[0-9A-Z]{16}\b|\bBearer\s+[A-Za-z0-9._~+/=-]{16,}", re.I)
_LONG_TOKEN = re.compile(r"\b(?=[A-Za-z0-9_-]*\d)(?=[A-Za-z0-9_-]*[A-Za-z])[A-Za-z0-9_-]{32,}\b")


def _luhn(digits: str) -> bool:
    total = 0
    for index, char in enumerate(reversed(digits)):
        value = int(char)
        if index % 2:
            value = value * 2 - 9 if value > 4 else value * 2
        total += value
    return total % 10 == 0


def redact(text: str) -> str:
    """The text with emails, card numbers (Luhn-valid digit runs), API keys and long tokens replaced by markers."""
    def card(found):
        digits = re.sub(r"\D", "", found[0])
        return "[card]" if 13 <= len(digits) <= 19 and _luhn(digits) else found[0]
    text = _KEY.sub("[secret]", text)
    text = _EMAIL.sub("[email]", text)
    text = _CARD.sub(card, text)
    return _LONG_TOKEN.sub("[secret]", text)


def _span(seconds: float) -> str:
    seconds = max(0, int(seconds))
    for size, unit in ((86400, "day"), (3600, "hour"), (60, "minute")):
        if seconds >= size:
            count = seconds // size
            return f"{count} {unit}{'' if count == 1 else 's'}"
    return "less than a minute"


def _ago(seconds: float) -> str:
    span = _span(seconds)
    return "just now" if span.startswith("less") else f"{span} ago"


def _default_reader(handle: int):
    from . import screenmap
    return screenmap.read(handle)


def _default_active() -> dict:
    from . import desktop
    return desktop.active_window()


class ScreenMemory:
    def __init__(self, data_dir, reader=_default_reader, active=_default_active, clock=time.time,
                 interval: float = 15, retention_days: float = 7, max_bytes: int = 100 * 1024 * 1024):
        self._dir = Path(data_dir)
        self._dir.mkdir(parents=True, exist_ok=True)
        self._db_path = self._dir / "screen_memory.db"
        self._words_path = self._dir / "screen_memory_exclusions.json"
        self._reader, self._active, self._clock = reader, active, clock
        self._interval, self._retention, self._max_bytes = interval, retention_days * 86400, max_bytes
        self._lock = threading.RLock()
        self._stop = threading.Event()
        self._thread: threading.Thread | None = None
        self._on_since: float | None = None
        self._paused = False
        self._last_hash = ""
        self._last_purge = 0.0
        self._exclusions = self._load_exclusions()
        with self._connect() as db:
            db.execute("CREATE VIRTUAL TABLE IF NOT EXISTS shots USING fts5(ts UNINDEXED, title, body)")

    @contextlib.contextmanager
    def _connect(self):
        """A short-lived connection that commits and is closed, so VACUUM never meets an open transaction."""
        db = sqlite3.connect(self._db_path)
        try:
            with db:
                yield db
        finally:
            db.close()

    def _load_exclusions(self) -> list[str]:
        try:
            saved = json.loads(self._words_path.read_text(encoding="utf-8"))
            return sorted({str(word).casefold() for word in saved} | set(DEFAULT_EXCLUSIONS))
        except (OSError, ValueError, TypeError):
            return list(DEFAULT_EXCLUSIONS)

    def excluded(self, title: str) -> bool:
        lowered = title.casefold()
        return any(word in lowered for word in self._exclusions)

    def exclude(self, word: str) -> dict:
        """Stop remembering windows whose title holds ``word``, and delete what was already kept from them."""
        word = re.sub(r"\s+", " ", word.strip().casefold())
        if len(word) < 2:
            raise ValueError("Say which word or app to stop remembering")
        with self._lock:
            if word not in self._exclusions:
                self._exclusions.append(word)
                self._words_path.write_text(json.dumps(self._exclusions), encoding="utf-8")
            with self._connect() as db:
                gone = db.execute("DELETE FROM shots WHERE lower(title) LIKE ? ESCAPE '\\'",
                                  (f"%{self._like(word)}%",)).rowcount
            self._vacuum()
        return {"verified": True, "deleted": gone,
                "say": f"I will not remember windows with {word} in the title"
                       + (f", and I deleted {gone} earlier notes." if gone else ".")}

    @staticmethod
    def _like(word: str) -> str:
        return word.replace("\\", "\\\\").replace("%", "\\%").replace("_", "\\_")

    def _vacuum(self):
        db = sqlite3.connect(self._db_path, isolation_level=None)
        try:
            db.execute("VACUUM")
        finally:
            db.close()

    # ---- switching on and off -------------------------------------------------------------------------------

    def start(self, thread: bool = True) -> dict:
        with self._lock:
            self._paused = False
            if self._on_since is None:
                self._on_since = self._clock()
            if thread and not (self._thread and self._thread.is_alive() and not self._stop.is_set()):
                self._stop = threading.Event()  # a stopping thread keeps its own, already set, event
                self._thread = threading.Thread(target=self._run, args=(self._stop,), name="screen-memory",
                                                daemon=True)
                self._thread.start()
        return {"verified": True, "say": (
            f"Screen memory is on. Every {int(self._interval)} seconds I keep the words visible in the window you "
            "are using, such as titles, labels, links and text, with the time and window name. I never keep "
            "pictures, passwords, or text from banking, password-manager, private-browsing and similar windows, and "
            "I blank emails, card numbers and keys. Notes are deleted after "
            f"{self._retention / 86400:g} days and stay on this computer. Say stop remembering to turn it off.")}

    def stop(self, pause: bool = False) -> dict:
        """Stop sampling. A pause keeps the thread and the 'on since' time; a stop ends both. Notes are kept."""
        with self._lock:
            if pause:
                self._paused = True
            else:
                self._stop.set()
                self._on_since, self._paused, self._last_hash = None, False, ""
        return {"verified": True, "say": "Screen memory paused. Say resume to continue." if pause
                else "Screen memory is off. I kept what is already saved; say forget everything to delete it."}

    def _run(self, stop):
        while not stop.wait(self._interval):
            try:
                self.sample()
            except Exception:  # a window closing mid-read must never end the loop
                continue

    # ---- sampling -------------------------------------------------------------------------------------------

    def sample(self) -> bool:
        """Take one reading of the active window. True when something new was stored."""
        if self._on_since is None or self._paused:
            return False
        window = self._active()
        title = (window.get("title") or "").strip()
        if not title or OWN_WINDOW in title.casefold() or self.excluded(title):
            return False
        words, seen = [], set()
        for element in self._reader(window["handle"]):
            if element.kind not in TEXT_KINDS or not element.name or getattr(element, "password", False):
                continue
            if element.kind == "Edit" and "password" in element.name.casefold():
                continue
            name = redact(re.sub(r"\s+", " ", element.name))
            if name.casefold() not in seen:
                seen.add(name.casefold())
                words.append(name)
        body = "\n".join(words)[:MAX_CHARS]
        digest = hashlib.sha1(f"{title}\n{body}".encode()).hexdigest()
        if not body or digest == self._last_hash:
            return False
        now = self._clock()
        with self._lock, self._connect() as db:
            if self._on_since is None or self._paused or self.excluded(title):
                return False  # switched off or excluded while the window was being read
            db.execute("INSERT INTO shots(ts, title, body) VALUES (?, ?, ?)", (now, redact(title), body))
        self._last_hash = digest
        self._housekeeping(now)
        return True

    def _housekeeping(self, now: float):
        if now - self._last_purge < PURGE_EVERY and self._db_path.stat().st_size <= self._max_bytes:
            return
        self._last_purge = now
        self.purge(now)

    def purge(self, now: float | None = None) -> int:
        """Delete rows past retention, then the oldest fifth while the file is over its cap. Returns rows removed."""
        now = self._clock() if now is None else now
        with self._lock:
            with self._connect() as db:
                removed = db.execute("DELETE FROM shots WHERE CAST(ts AS REAL) < ?", (now - self._retention,)).rowcount
            self._vacuum()
            while self._db_path.stat().st_size > self._max_bytes:
                with self._connect() as db:
                    total = db.execute("SELECT count(*) FROM shots").fetchone()[0]
                    if not total:
                        break
                    removed += db.execute("DELETE FROM shots WHERE rowid IN "
                                          "(SELECT rowid FROM shots ORDER BY CAST(ts AS REAL) LIMIT ?)",
                                          (max(1, total // 5),)).rowcount
                self._vacuum()
        return removed

    # ---- asking ---------------------------------------------------------------------------------------------

    @staticmethod
    def _match(query: str) -> str:
        words = re.findall(r"\w+", query)
        if not words:
            raise ValueError("Say what to look for")
        return " ".join(f'"{word}"' for word in words)

    def search(self, query: str, minutes: int = 0, app: str = "") -> dict:
        """Up to five best matches (bm25), each with when, window title and a snippet around the match."""
        sql = ("SELECT ts, title, snippet(shots, 2, '', '', ' ... ', ?) FROM shots WHERE shots MATCH ?")
        args: list = [SNIPPET_WORDS, self._match(query)]
        now = self._clock()
        if minutes > 0:
            sql += " AND CAST(ts AS REAL) >= ?"
            args.append(now - minutes * 60)
        if app.strip():
            sql += " AND lower(title) LIKE ? ESCAPE '\\'"
            args.append(f"%{self._like(app.strip().casefold())}%")
        sql += " ORDER BY bm25(shots) LIMIT ?"
        args.append(MAX_HITS)
        with self._lock, self._connect() as db:
            rows = db.execute(sql, args).fetchall()
        hits = [{"when": _ago(now - float(ts)), "title": title, "snippet": snippet.replace("\n", " ")}
                for ts, title, snippet in rows]
        say = "\n".join(f"{h['when']}, {h['title']}: {h['snippet']}" for h in hits)
        return {"hits": hits, "verified": True, "say": say or f"I do not remember seeing {query}."}

    def forget(self, minutes: int = 0, everything: bool = False) -> dict:
        """Delete the last ``minutes`` of notes, or all of them, and compact the file."""
        with self._lock:
            with self._connect() as db:
                if everything:
                    gone = db.execute("DELETE FROM shots").rowcount
                elif minutes > 0:
                    gone = db.execute("DELETE FROM shots WHERE CAST(ts AS REAL) >= ?",
                                      (self._clock() - minutes * 60,)).rowcount
                else:
                    raise ValueError("Say how many minutes to forget, or forget everything")
            self._vacuum()
            self._last_hash = ""
        return {"deleted": gone, "verified": True, "say": f"Deleted {gone} notes from screen memory."}

    def status(self) -> dict:
        with self._lock, self._connect() as db:
            count = db.execute("SELECT count(*) FROM shots").fetchone()[0]
        if self._on_since is None:
            state = "off"
        else:
            state = ("paused, on for " if self._paused else "on for ") + _span(self._clock() - self._on_since)
        return {"count": count, "on": self._on_since is not None and not self._paused, "verified": True,
                "say": f"Screen memory is {state}. It holds {count} notes."}
