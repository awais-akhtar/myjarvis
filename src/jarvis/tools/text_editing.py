"""Editing text by what it says: "select the last sentence", "copy the second paragraph", "replace budget with plan".

An editor offers no way to ask for "the last sentence", so the whole text is copied once, the span is worked out
here, and the caret is walked to it with arrow keys. Before anything is changed the selection is copied back and
compared with what was meant; if it differs, nothing is touched. The person's own clipboard is put back afterwards,
except after a copy or a cut, which are meant to fill it.
"""
import re
import time

from . import desktop
from .base import Tool
from .extras import Extras

ORDINALS = {"first": 1, "second": 2, "third": 3, "fourth": 4, "fifth": 5, "sixth": 6, "seventh": 7, "eighth": 8,
            "ninth": 9, "tenth": 10}
PARTS = ("word", "sentence", "line", "paragraph")
FORMATS = {"bold": "ctrl+b", "italic": "ctrl+i", "underline": "ctrl+u"}
ACTIONS = {"select", "copy", "cut", "delete", "bold", "italic", "underline", "replace", "move"}
MOVES = {"start of line": "home", "end of line": "end", "start of document": "ctrl+home", "end of document": "ctrl+end"}
MAX_TEXT = 20000
MAX_REPLACEMENTS = 20
STEP_SECONDS = 0.003
SETTLE_SECONDS = 0.15
_WORD = re.compile(r"[\w'’-]+")
_SENTENCE = re.compile(r"[^.!?\n]+(?:[.!?]+|(?=\n)|$)")


def spans(text: str, part: str) -> list[tuple[int, int]]:
    """Where each word, sentence, line or paragraph starts and ends, with no spaces or line breaks around it."""
    if part == "word":
        return [m.span() for m in _WORD.finditer(text)]
    if part == "sentence":
        found = []
        for m in _SENTENCE.finditer(text):
            lead = len(m[0]) - len(m[0].lstrip())
            body = m[0].strip()
            if body:
                found.append((m.start() + lead, m.start() + lead + len(body)))
        return found
    if part == "line":
        return [m.span() for m in re.finditer(r"[^\n]*\S[^\n]*", text)]
    if part == "paragraph":
        blocks = [m.span() for m in re.finditer(r"\S(?:[^\n]|\n(?!\s*\n))*", text)]
        return [(a, a + len(text[a:b].rstrip())) for a, b in blocks]
    raise ValueError("I can work with words, sentences, lines and paragraphs")


def choose_span(text: str, part: str, which: str = "last", count: int = 1) -> tuple[int, int]:
    """The span meant by "the last two sentences", "the third word" and so on."""
    found = spans(text, part)
    count = max(int(count or 1), 1)
    if not found:
        raise ValueError(f"I see no {part} there")
    which = which.lower().strip() or "last"
    if which == "last":
        first = len(found) - count
    elif which in ORDINALS or which.isdigit():
        first = (ORDINALS.get(which) or int(which)) - 1
    else:
        raise ValueError("Say first, second, third, last or a number")
    if first < 0 or first + count > len(found):
        raise ValueError(f"There are only {len(found)} {part}s")
    return found[first][0], found[first + count - 1][1]


def _plain(text: str) -> str:
    return text.replace("\r\n", "\n").replace("\r", "\n")


class Keyboard:
    """Real key presses, in the window that was in front when the edit began."""

    def press(self, key: str, count: int = 1):
        import pyautogui
        if "+" in key:
            for _ in range(count):
                pyautogui.hotkey(*key.split("+"))
        else:
            pyautogui.press(key, presses=count, interval=STEP_SECONDS, _pause=False)


class Clipboard:
    def get(self) -> str:
        import win32clipboard
        for _ in range(10):
            try:
                win32clipboard.OpenClipboard()
                try:
                    return (win32clipboard.GetClipboardData(win32clipboard.CF_UNICODETEXT)
                            if win32clipboard.IsClipboardFormatAvailable(win32clipboard.CF_UNICODETEXT) else "")
                finally:
                    win32clipboard.CloseClipboard()
            except Exception:
                time.sleep(0.05)
        return ""

    def set(self, text: str):
        import win32clipboard
        for _ in range(10):
            try:
                win32clipboard.OpenClipboard()
                try:
                    win32clipboard.EmptyClipboard()
                    if text:
                        win32clipboard.SetClipboardData(win32clipboard.CF_UNICODETEXT, text)
                    return
                finally:
                    win32clipboard.CloseClipboard()
            except Exception:
                time.sleep(0.05)


class TextEditor:
    def __init__(self, keyboard=None, clipboard=None, target=desktop.target_window, typer=desktop.type_unicode,
                 refuse_if=Extras._password_focused, sleep=time.sleep, forget=None):
        self.keys, self.clip = keyboard or Keyboard(), clipboard or Clipboard()
        self._target, self._typer, self._refuse_if, self._sleep = target, typer, refuse_if, sleep
        self.forget = forget  # told when text was removed, so "delete that" cannot erase more than was typed

    # ---- reading and moving
    def _read_all(self) -> str:
        self.keys.press("ctrl+a")
        self.keys.press("ctrl+c")
        self._sleep(SETTLE_SECONDS)
        return _plain(self.clip.get())

    def _walk(self, start: int, end: int, total: int, from_start: bool = False):
        """Select ``start`` to ``end`` of a text ``total`` long, from whichever end of it is nearer."""
        if from_start or start <= total - end:
            self.keys.press("ctrl+home")
            self.keys.press("right", start)
            self.keys.press("shift+right", end - start)
        else:
            self.keys.press("ctrl+end")
            self.keys.press("left", total - end)
            self.keys.press("shift+left", end - start)

    def _selected(self, expected: str) -> bool:
        self.keys.press("ctrl+c")
        self._sleep(SETTLE_SECONDS)
        return _plain(self.clip.get()) == expected

    def _select(self, text: str, start: int, end: int, saved: str, from_start: bool = False) -> bool:
        """Select a span and check that exactly it is selected; on a mismatch leave the caret where it was."""
        self._walk(start, end, len(text), from_start)
        if self._selected(text[start:end]):
            return True
        self.clip.set(saved)
        self.keys.press("right")
        return False

    # ---- the one operation
    def edit_text(self, action: str, part: str = "sentence", which: str = "last", count: int = 1, target: str = "",
                  new: str = ""):
        action = action.lower().strip()
        if action not in ACTIONS:
            return _say("I can select, copy, cut, delete, bold, italic, underline, replace and move.", False)
        window = self._target()
        if reason := self._refuse_if():
            return _say(str(reason), False)
        if action == "move":
            key = MOVES.get(part.lower().strip())
            if not key:
                return _say("I can go to the start or end of the line or the document.", False)
            self.keys.press(key)
            return _say(f"Moved to the {part}.")
        saved = self.clip.get()
        try:
            return self._edit(action, part.lower().strip(), which, count, target, new, saved, window)
        except ValueError as error:
            self.clip.set(saved)
            return _say(str(error), False)
        finally:
            if action not in {"copy", "cut"}:
                self.clip.set(saved)

    def _edit(self, action, part, which, count, target, new, saved, window):
        text = self._read_all()
        if not text.strip() or len(text) > MAX_TEXT:
            self.keys.press("right")
            raise ValueError("There is no text here to work with." if not text.strip()
                             else "That is too much text to edit by voice.")
        if action == "replace":
            return self._replace(text, target, new, saved, window)
        if target:
            at = text.lower().find(target.lower())
            if at < 0:
                self.keys.press("right")
                raise ValueError(f"I do not see '{target}' in the text.")
            start, end = at, at + len(target)
        else:
            try:
                start, end = choose_span(text, part or "sentence", which, count)
            except ValueError:
                self.keys.press("right")
                raise
        if not self._select(text, start, end, saved):
            return _say("I could not select exactly that, so I changed nothing.", False)
        chosen = text[start:end]
        if action in FORMATS:
            self.keys.press(FORMATS[action])
            return _say(f"Made it {action}.")
        if action == "copy":
            return _say(f"Copied: {chosen[:60]}")
        if action == "select":
            return _say(f"Selected: {chosen[:60]}")
        if window["handle"] != self._target()["handle"]:
            raise ValueError("The window changed, so I did not remove anything.")
        self.keys.press("ctrl+x" if action == "cut" else "delete")
        if self.forget:
            self.forget()
        return _say(f"{'Cut' if action == 'cut' else 'Deleted'}: {chosen[:60]}")

    def _replace(self, text, target, new, saved, window):
        if not target:
            raise ValueError("Say what to replace.")
        found = [m.start() for m in re.finditer(re.escape(target), text, re.I)]
        if not found:
            self.keys.press("right")
            raise ValueError(f"I do not see '{target}' in the text.")
        done = 0
        for at in reversed(found[:MAX_REPLACEMENTS]):  # last first, so the places still to do do not move
            if not self._select(text, at, at + len(target), saved, from_start=True):
                raise ValueError(f"I replaced {done} and then could not select the next one exactly.")
            if window["handle"] != self._target()["handle"]:
                raise ValueError("The window changed, so I stopped.")
            self.keys.press("delete")
            if new:
                self._typer(window["handle"], new)
            done += 1
        if self.forget:
            self.forget()
        return _say(f"Replaced {done} '{target}' with '{new}'." if len(found) > 1 else f"Replaced '{target}'.")

    def tools(self):
        s, i = "string", "integer"
        return {"edit_text": Tool(
            "Select, copy, cut, delete, bold, replace or move around text by words: part is word, sentence, line or "
            "paragraph; which is first, second, last or a number.", self.edit_text,
            {"action": s, "part": s, "which": s, "count": i, "target": s, "new": s}, ("action",))}


def _say(text: str, verified: bool = True) -> dict:
    return {"say": text, "verified": verified}
