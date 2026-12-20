"""Opt-in clipboard history kept in memory.

The history exists only after the user asks for it, lives only in memory, and reaches disk only when the user
says "save my clipboard history". Anything that looks like a secret is never stored: a card number (Luhn check),
an "sk-", AWS "AKIA" or bearer-style key, or a long single token mixing letters and digits, which is what
generated passwords and API keys look like. False positives are the cheap failure here.
"""
import re
import threading

MAX_ITEMS = 25
MAX_CHARS = 2000


def _luhn(digits: str) -> bool:
    total = 0
    for i, ch in enumerate(reversed(digits)):
        n = int(ch)
        if i % 2:
            n = n * 2 - 9 if n > 4 else n * 2
        total += n
    return total % 10 == 0


def looks_secret(text: str) -> bool:
    stripped = text.strip()
    digits = re.sub(r"[ -]", "", stripped)
    if digits.isdigit() and 13 <= len(digits) <= 19 and _luhn(digits):
        return True
    if re.search(r"\bsk-[A-Za-z0-9_-]{8,}|\bAKIA[0-9A-Z]{12,}|\bbearer\s+[A-Za-z0-9._~+/=-]{10,}", stripped, re.I):
        return True
    return (len(stripped) >= 16 and not re.search(r"\s", stripped) and bool(re.search(r"[a-z]", stripped))
            and bool(re.search(r"[A-Z]", stripped)) and bool(re.search(r"\d", stripped)))


class ClipboardHistory:
    def __init__(self, reader, setter, save_path=None, interval=1.0):
        """``reader()`` returns the clipboard text; ``setter(text)`` replaces it; ``save_path`` is for saving."""
        self._reader, self._setter, self._save_path, self._interval = reader, setter, save_path, interval
        self._items: list[str] = []  # newest first
        self._lock = threading.Lock()
        self._stop = threading.Event()
        self._thread = None

    def poll_once(self):
        try:
            text = self._reader()
        except Exception:
            return
        if not isinstance(text, str) or not text.strip() or looks_secret(text):
            return
        text = text[:MAX_CHARS]
        with self._lock:
            if self._items and self._items[0] == text:
                return
            if text in self._items:
                self._items.remove(text)
            self._items.insert(0, text)
            del self._items[MAX_ITEMS:]

    def _run(self, stop):
        while not stop.wait(self._interval):
            self.poll_once()

    def start(self):
        if not (self._thread and self._thread.is_alive() and not self._stop.is_set()):
            self._stop = threading.Event()
            self._thread = threading.Thread(target=self._run, args=(self._stop,), daemon=True)
            self._thread.start()
        return {"say": "Clipboard history is on. It stays in memory and skips anything that looks like a secret.",
                "verified": True}

    def stop(self):
        self._stop.set()

    @staticmethod
    def _short(text: str) -> str:
        flat = " ".join(text.split())
        return flat if len(flat) <= 80 else flat[:77] + "..."

    def _snapshot(self):
        with self._lock:
            return list(self._items)

    def list_items(self, count: int = 5):
        items = self._snapshot()[:max(1, min(count, MAX_ITEMS))]
        if not items:
            return {"count": 0, "say": "The clipboard history is empty. Say start clipboard history if it is off.",
                    "verified": True}
        return {"count": len(items), "verified": True,
                "say": "\n".join(f"{n}: {self._short(t)}" for n, t in enumerate(items, 1))}

    def get_item(self, number: int):
        items = self._snapshot()
        if not 1 <= number <= len(items):
            return {"say": f"There is no copy number {number}.", "verified": True}
        return {"say": f"Copy {number}: {self._short(items[number - 1])}", "verified": True}

    def paste_item(self, number: int):
        """Put copy ``number`` on the clipboard. The user presses paste; no keys are sent."""
        items = self._snapshot()
        if not 1 <= number <= len(items):
            return {"say": f"There is no copy number {number}.", "verified": True}
        done = self._setter(items[number - 1])
        if isinstance(done, dict) and done.get("verified") is False:
            return {"say": f"Copy {number} did not reach the clipboard.", "verified": False}
        return {"say": f"Copy {number} is on the clipboard. Press Control V to paste it.", "verified": True}

    def clear(self):
        with self._lock:
            self._items.clear()
        return {"say": "Clipboard history cleared.", "verified": True}

    def save(self):
        """Write the history to ``save_path`` as plain text, only because the user asked."""
        items = self._snapshot()
        if not self._save_path:
            return {"say": "No save location is configured.", "verified": False}
        if not items:
            return {"say": "There is nothing to save, so I left any earlier saved file as it was.", "verified": False}
        self._save_path.parent.mkdir(parents=True, exist_ok=True)
        self._save_path.write_text("\n\n".join(items), encoding="utf-8")
        return {"say": f"Saved {len(items)} copies to {self._save_path}.", "verified": True}
