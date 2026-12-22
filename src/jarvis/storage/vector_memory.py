"""Memory that finds things by meaning-ish similarity, kept in the same SQLite file and searched with FAISS.

Text is stored in SQLite, which is the one source of truth. The FAISS index is built from it when Jarvis starts and
kept up to date as rows change, so there is no second file to fall out of step. Vectors are made on this computer
from hashed words, word pairs and letter triples. No model is downloaded and nothing is sent anywhere. That finds
shared words and close spellings ("scary" will not find "horror"), but it is not true semantic search. When the
faiss package is missing, the same search runs on numpy so that memory still works.
"""
import re
import sqlite3
import threading
import zlib
from collections.abc import Sequence
from contextlib import closing
from typing import NamedTuple

import numpy as np

DIMENSION = 512
MAX_TEXT = 400
MAX_TURNS = 5000
FLOOR = 0.3  # below this a hit shares too little with the question to be worth mentioning
_STOP = frozenset([
    "a", "an", "the", "and", "or", "but", "of", "to", "in", "on", "at", "for", "with", "from", "by", "is",
    "are", "was", "were", "be", "been", "it", "its", "this", "that", "these", "those", "i", "me", "my", "you",
    "your", "we", "our", "he", "she", "they", "them", "do", "does", "did", "can", "could", "would", "should",
    "will", "just", "so", "as", "if", "then", "than", "please", "okay", "ok", "jarvis", "what", "about",
    "which", "who", "where", "how", "when", "why", "any", "some", "there", "here", "have", "has", "had", "not",
    "no", "yes"
])
_WORD = re.compile(r"[a-z0-9']+")
_SECRET = re.compile(r"pass(?:word|code|wd)|secret|token|api[ _-]?key|\bpin\b|card number|cvv|one[- ]time", re.I)
_PRIVATE_ORDER = re.compile(r"^(?:write|type|dictate|say|reply|tell)\b", re.I)  # words being typed are not remembered
# Questions about memory itself would only fill the memory with questions about memory.
_ABOUT_MEMORY = re.compile(r"^(?:what|which) (?:did|have) (?:i|we)\b|^(?:search|look through) my (?:memory|history)|"
                           r"^(?:remember|forget) (?:that|my|what)|^(?:list|show) (?:my )?(?:memories|routines)", re.I)


class Hit(NamedTuple):
    kind: str
    text: str
    created: str
    score: float


def _stem(word: str) -> str:
    for suffix in ("ing", "ed", "es", "s"):
        if len(word) > len(suffix) + 3 and word.endswith(suffix):
            return word[:-len(suffix)]
    return word


def clean(text: str) -> str:
    """The text with anything UTF-8 cannot hold (a stray half of an emoji, say) replaced, so it can be stored."""
    return str(text).encode("utf-8", "replace").decode("utf-8")


def embed(text: str) -> np.ndarray:
    """A unit-length vector of hashed features; two texts that share words and word pairs point the same way."""
    text = clean(text)
    vector = np.zeros(DIMENSION, dtype="float32")
    words = [_stem(w) for w in _WORD.findall(text.lower()) if w not in _STOP]

    def add(feature: str, weight: float):
        code = zlib.crc32(feature.encode())
        vector[code % DIMENSION] += weight if code >> 16 & 1 else -weight  # a sign bit keeps collisions from adding up

    for word in words:
        add("w:" + word, 1.0)
        padded = f"^{word}$"
        for i in range(len(padded) - 2):
            add("c:" + padded[i:i + 3], 0.25)
    for first, second in zip(words, words[1:], strict=False):
        add(f"b:{first} {second}", 0.7)
    length = float(np.linalg.norm(vector))
    return vector / length if length else vector


class _Index:
    """FAISS inner-product search by row id, or the same thing on numpy when faiss is not installed."""

    def __init__(self):
        try:
            import faiss
            self._faiss = faiss
            self._index = faiss.IndexIDMap2(faiss.IndexFlatIP(DIMENSION))
        except ImportError:
            self._faiss, self._rows = None, {}

    def add(self, row: int, vector: np.ndarray):
        if self._faiss:
            self._index.add_with_ids(vector.reshape(1, -1), np.array([row], dtype="int64"))
        else:
            self._rows[row] = vector

    def remove(self, rows: Sequence[int]):
        if self._faiss:
            self._index.remove_ids(np.array(list(rows), dtype="int64"))
        else:
            for row in rows:
                self._rows.pop(row, None)

    def search(self, vector: np.ndarray, count: int) -> list[tuple[int, float]]:
        if self._faiss:
            if not self._index.ntotal:
                return []
            scores, rows = self._index.search(vector.reshape(1, -1), min(count, self._index.ntotal))
            return [(int(r), float(s)) for r, s in zip(rows[0], scores[0], strict=True) if r >= 0]
        ranked = sorted(((float(v @ vector), row) for row, v in self._rows.items()), reverse=True)[:count]
        return [(row, score) for score, row in ranked]


def worth_keeping(text: str) -> bool:
    """False for typed dictation, anything that looks like a password, and what is too short to be useful."""
    text = text.strip()
    return (len(text) >= 6 and not _SECRET.search(text) and not _PRIVATE_ORDER.match(text)
            and not _ABOUT_MEMORY.match(text))


class VectorMemory:
    def __init__(self, database):
        self.database = database
        self._lock = threading.Lock()
        self._index = _Index()
        with self._db() as db:
            db.execute("CREATE TABLE IF NOT EXISTS vectors (id INTEGER PRIMARY KEY, kind TEXT NOT NULL, "
                       "text TEXT NOT NULL, created TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP, UNIQUE(kind, text))")
            rows = db.execute("SELECT id, text FROM vectors").fetchall()
        for row, text in rows:
            self._index.add(row, embed(text))

    def _db(self):
        return closing(sqlite3.connect(self.database))

    def add(self, kind: str, text: str) -> bool:
        """Keep one piece of text under a kind such as "fact" or "turn". False when it is not worth keeping."""
        text = re.sub(r"\s+", " ", clean(text)).strip()[:MAX_TEXT]
        if not text or (kind != "fact" and not worth_keeping(text)):
            return False
        with self._lock, self._db() as db, db:
            cursor = db.execute("INSERT OR IGNORE INTO vectors(kind, text) VALUES (?, ?)", (kind, text))
            if cursor.rowcount:
                self._index.add(cursor.lastrowid, embed(text))
            if kind == "turn":
                self._trim(db)
        return True

    def _trim(self, db):
        old = [r[0] for r in db.execute("SELECT id FROM vectors WHERE kind = 'turn' ORDER BY id DESC LIMIT -1 OFFSET ?",
                                        (MAX_TURNS,))]
        if old:
            db.executemany("DELETE FROM vectors WHERE id = ?", [(r,) for r in old])
            self._index.remove(old)

    def search(self, query: str, kinds: Sequence[str] = (), limit: int = 5, floor: float = FLOOR) -> list[Hit]:
        probe = embed(query)
        if not probe.any():
            return []
        with self._lock:
            found = self._index.search(probe, limit * 6 + 10)
        if not found:
            return []
        scores = dict(found)
        marks = ",".join("?" * len(scores))
        with self._db() as db:
            rows = db.execute(f"SELECT id, kind, text, created FROM vectors WHERE id IN ({marks})", list(scores))
            hits = [Hit(kind, text, created, scores[row]) for row, kind, text, created in rows
                    if not kinds or kind in kinds]
        return sorted((h for h in hits if h.score >= floor), key=lambda h: -h.score)[:limit]

    def forget(self, kind: str, text: str = "") -> int:
        """Remove one text of a kind, or every text of that kind when none is given."""
        with self._lock, self._db() as db, db:
            rows = [r[0] for r in db.execute(
                "SELECT id FROM vectors WHERE kind = ?" + (" AND text = ?" if text else ""),
                (kind, text.strip()[:MAX_TEXT]) if text else (kind,))]
            if rows:
                db.executemany("DELETE FROM vectors WHERE id = ?", [(r,) for r in rows])
                self._index.remove(rows)
        return len(rows)

    def count(self, kind: str) -> int:
        with self._db() as db:
            return db.execute("SELECT COUNT(*) FROM vectors WHERE kind = ?", (kind,)).fetchone()[0]

    def sync(self, kind: str, texts: Sequence[str]):
        """Make sure every text in an older table has a vector, so memories saved before this existed are found."""
        for text in texts:
            self.add(kind, text)
