"""Writing by voice into the window the person is working in: "write ...", "give two line space", "save it".

Enter is pressed as a real key (never sent as a Unicode character, which Notepad and others do not treat as a new
line), and never after the text. In chat and terminal windows, where Enter sends or runs, composed text is joined
into one line. Password boxes are refused with the same check dictation uses.
"""
import re
import threading
import time

from . import desktop, focus
from .base import Tool
from .extras import Extras

MAX_COUNT = 20
TYPING_TOOLS = ("write_text", "write_line", "new_line", "blank_lines", "press_tab", "add_space", "compose_text")
MAX_TEXT = 4000
COMPOSE_SECONDS = 60
SAVE_WAIT_SECONDS = 1.5
# Windows where Enter sends a message or runs a command.
CHATS = re.compile(r"whatsapp|telegram|discord|slack|teams|messenger|signal|skype|\bchat\b|chatgpt|\bclaude\b|"
                   r"copilot|gemini", re.I)
_ENTER_ACTS = re.compile(CHATS.pattern + r"|powershell|command prompt|cmd\.exe|terminal|mingw|git bash|\bbash\b|"
                         r"ubuntu|\bwsl\b", re.I)
_PREAMBLE = re.compile(r"(?:sure|certainly|of course|absolutely|okay|ok)\b.{0,100}[:!.]|"
                       r"(?:here(?:'s| is| are)|below is)\b.{0,100}:", re.I)
_CLOSER = re.compile(r"(?:let me know|i hope this helps|feel free to)\b.*", re.I)


def clean_reply(reply: str) -> str:
    """The text to type from a model reply: no reasoning, preamble, sign-off to the user, or markdown."""
    text = re.sub(r"<think>.*?(?:</think>|\Z)", "", str(reply), flags=re.S | re.I).replace("\r", "")
    lines = []
    for line in text.split("\n"):
        line = line.rstrip()
        if line.lstrip().startswith("```"):
            continue
        line = re.sub(r"^\s*#{1,6}\s*|^\s*>\s?", "", line)
        line = re.sub(r"^(\s*)[*+•]\s+", r"\1- ", line)
        line = re.sub(r"(\*\*|__)(.+?)\1", r"\2", line)
        line = re.sub(r"(?<![\w*])\*(?!\s)([^*]+?)\*(?![\w*])|`([^`]*)`", lambda m: m[1] or m[2] or "", line)
        lines.append(line)
    text = "\n".join(lines).strip()
    first, _, rest = text.partition("\n")
    if rest and _PREAMBLE.fullmatch(first.strip()):
        text = rest.strip()
    head, _, last = text.rpartition("\n")
    if head and _CLOSER.fullmatch(last.strip()):
        text = head.strip()
    if len(text) > 1 and text[0] == text[-1] == '"' and '"' not in text[1:-1]:
        text = text[1:-1].strip()
    return re.sub(r"\n{3,}", "\n\n", text)[:MAX_TEXT].rstrip()


def _bare(title: str) -> str:
    return title.lstrip("*● ")


def _unsaved(title: str) -> bool:
    return title.startswith(("*", "●"))


def _focus(handle):
    if desktop.active_window()["handle"] != handle:
        desktop.window_action(handle, "focus")


def _halt(cancel_event=None, pause_event=None):
    """Wait while paused; raise once Stop was pressed. Keys such as Enter have no such check of their own."""
    while pause_event and pause_event.is_set() and not (cancel_event and cancel_event.is_set()):
        time.sleep(0.05)
    if cancel_event and cancel_event.is_set():
        raise InterruptedError("Typing stopped")


def _erase(handle, count, cancel_event=None, pause_event=None):
    """Backspaces in one go; press_key would wait half a second after every one."""
    import pyautogui
    for _ in range(count):
        _halt(cancel_event, pause_event)
        if desktop.active_window()["handle"] != handle:
            raise ValueError("The expected window is no longer active")
        pyautogui.press("backspace")


def _result(say: str, verified: bool = True) -> dict:
    return {"say": say, "verified": verified}


class Writer:
    def __init__(self, compose, target=desktop.target_window, typer=desktop.type_unicode, press=desktop.press_key,
                 erase=_erase, refuse_if=Extras._password_focused, focus_window=None, popup=None,
                 cancel_event=None, pause_event=None, timeout=COMPOSE_SECONDS, sleep=time.sleep, stream=None):
        """``compose(prompt) -> str`` asks the local model. The other arguments are replaceable for tests."""
        self._stream = stream  # optional compose(prompt, on_text), to type while the model is still writing
        self._compose, self._target, self._typer, self._press = compose, target, typer, press
        real = target is desktop.target_window  # with a fake target, nothing real may be touched by default
        self._focus = focus_window or (_focus if real else lambda handle: None)
        self._popup = popup or (self._real_popup if real else lambda handle: "")
        self._erase_keys, self._refuse_if, self._sleep, self._timeout = erase, refuse_if, sleep, timeout
        self._events = (cancel_event, pause_event) if cancel_event or pause_event else ()
        self._halt = lambda: _halt(cancel_event, pause_event)
        # What was last typed, and where: for "delete that" and for spacing the next words.
        self._last: dict | None = None

    @staticmethod
    def _real_popup(handle):
        dialog = focus.modal_popup(handle)
        return desktop._window_title(dialog) if dialog else ""

    # --- shared steps ---
    def _window(self):
        window = self._target()
        self._focus(window["handle"])
        return window

    def _previous(self, window) -> str:
        """What was last typed, if it was typed into this same window and document; otherwise ""."""
        last = self._last
        if last and last["handle"] == window["handle"] and last["title"] == _bare(window["title"]):
            return last["text"]
        return ""

    def _send(self, window, text):
        handle = window["handle"]
        if "\n" in text and _ENTER_ACTS.search(window["title"]):
            raise ValueError("Enter would send or run it in this window. Say press enter if that is what you want")
        for part in re.split(r"([\n\t])", text):
            self._halt()
            if part in ("\n", "\t"):
                self._press(handle, "enter" if part == "\n" else "tab")
            elif part:
                self._typer(handle, part, *self._events)

    def _put(self, window, text, say):
        """Type ``text`` (newlines and tabs as keys) into ``window`` and remember it."""
        if reason := self._refuse_if():
            return _result(str(reason), False)
        handle = window["handle"]
        previous, self._last = self._last, None  # a failure part way leaves an unknown amount typed
        if "\n" in text and _ENTER_ACTS.search(window["title"]):
            self._last = previous  # refused before anything is typed, so what was there still stands
        self._send(window, text)
        now = self._target()
        title = now["title"] if now["handle"] == handle else window["title"]
        self._last = {"handle": handle, "title": _bare(title), "text": text}
        return _result(say)

    def _safely(self, action):
        try:
            return action()
        except InterruptedError:
            return _result("Stopped typing.", False)
        except (ValueError, RuntimeError, OSError) as error:
            return _result(f"I could not type there: {error}", False)

    def _type(self, text, say):
        return self._safely(lambda: self._put(self._window(), text, say))

    # --- commands ---
    def write_text(self, text: str):
        def action():
            window = self._window()
            before = self._previous(window)
            space = " " if before and not before[-1].isspace() and text[:1] not in " .,;:!?\n\t" else ""
            return self._put(window, space + text, "Written.")
        if not text:
            return _result("There is nothing to write.", False)
        return self._safely(action)

    def write_line(self, text: str, position: str = "new"):
        """``position``: "first" types where the cursor is, "new" starts a new line, "any" only after our own text."""
        def action():
            window = self._window()
            before = self._previous(window)
            needed = position != "first" and not before.endswith("\n") and (position == "new" or bool(before))
            return self._put(window, ("\n" if needed else "") + text, "Written.")
        if not text:
            return _result("There is nothing to write.", False)
        return self._safely(action)

    def new_line(self, count: int = 1):
        count = min(max(count, 1), MAX_COUNT)
        return self._type("\n" * count, "New line." if count == 1 else f"{count} new lines.")

    def blank_lines(self, count: int = 1):
        def action():
            window = self._window()
            # From the end of a line, one extra Enter is needed to leave that line first.
            enters = number + (0 if self._previous(window).endswith("\n") else 1)
            return self._put(window, "\n" * enters, f"Left {number} blank line{'s' if number > 1 else ''}.")
        number = min(max(count, 1), MAX_COUNT)
        return self._safely(action)

    def press_tab(self, count: int = 1):
        count = min(max(count, 1), MAX_COUNT)
        return self._type("\t" * count, "Tab." if count == 1 else f"{count} tabs.")

    def add_space(self, count: int = 1):
        count = min(max(count, 1), MAX_COUNT)
        return self._type(" " * count, "Space." if count == 1 else f"{count} spaces.")

    def _ask(self, prompt, on_partial=None):
        """(text, error). With ``on_partial``, it is called here with the reply so far while the model writes."""
        answer = {}

        def heard(text):
            answer["partial"] = text

        def run():
            try:
                answer["text"] = self._stream(prompt, heard) if on_partial and self._stream else self._compose(prompt)
            except Exception as error:  # any model failure is reported, never typed
                answer["error"] = str(error) or type(error).__name__

        worker = threading.Thread(target=run, daemon=True)
        worker.start()
        deadline = time.monotonic() + self._timeout
        while worker.is_alive() and time.monotonic() < deadline:
            worker.join(0.3)
            self._halt()
            if on_partial and worker.is_alive():
                on_partial(answer.get("partial", ""))
        self._halt()
        if worker.is_alive():
            return "", "the model took too long"
        return clean_reply(answer.get("text") or ""), answer.get("error", "")

    def _as_composed(self, window, start, typed):
        """Types each finished sentence while the model is still writing; ``typed`` collects what went in."""
        def partial(reply):
            text = clean_reply(reply)
            ends = [m.end() for m in re.finditer(r"[.!?](?=\s)|\n", text)]
            ready = text[:ends[-1]].rstrip() if ends else ""
            done = typed[0] if typed else ""
            if len(ready) <= len(done) or not ready.startswith(done) or _PREAMBLE.fullmatch(ready.split("\n")[0]):
                return
            if self._target()["handle"] != window["handle"] or self._refuse_if():
                return  # the person moved on; nothing is typed into the other window or a password box
            self._last = None  # what was typed before is no longer at the cursor
            if not done:
                self._send(window, start)
            self._send(window, ready[len(done):])
            typed[:] = [ready]
        return partial

    def compose_text(self, kind: str, topic: str, lines: int = 0):
        def action():
            window = self._window()  # chosen before the model runs, so a later switch of window stops the typing
            if reason := self._refuse_if():
                return _result(str(reason), False)
            size = f"{min(lines, MAX_COUNT)} lines" if lines > 0 else f"a {kind}"
            if lines > 0 and kind not in ("lines", "paragraph"):
                size = f"a {kind} of {min(lines, MAX_COUNT)} lines"
            extra = " Give the body only, with no subject line." if kind == "email body" else ""
            prompt = (f"Write {size} about: {topic}\nReply with only the text to be typed, as plain "
                      f"text with no markdown, no title and no introduction.{extra}")
            one_line = bool(_ENTER_ACTS.search(window["title"]))  # a chat or terminal, where Enter would send
            before = self._previous(window)
            start = (" " if one_line else "\n") if before and not before[-1].isspace() else ""
            typed = []  # what was already typed while the model was still writing
            live = not one_line and kind != "email body"
            text, error = self._ask(prompt, self._as_composed(window, start, typed) if live else None)
            if typed:
                whole = text.startswith(typed[0])  # cleaning the finished reply can change its beginning
                rest = text[len(typed[0]):] if whole else ""
                if self._target()["handle"] != window["handle"]:
                    return _result("You switched windows, so I stopped writing.", False)
                if reason := self._refuse_if():
                    return _result(str(reason), False)
                self._send(window, rest)
                self._last = {"handle": window["handle"], "title": _bare(window["title"]),
                              "text": start + typed[0] + rest}
                if error:
                    return _result(f"I could only write part of it: {error}.", False)
                if not whole:
                    return _result("Please check what I wrote; it may be incomplete.", False)
                return _result(f"I wrote the {kind} about {topic}.")
            if error or not text:
                return _result(f"I could not write that: {error or 'the model gave no text'}.", False)
            if kind == "email body":
                text = re.sub(r"\ASubject:.*\n+", "", text, flags=re.I)
            if one_line:
                text = " ".join(text.split())
            return self._put(window, start + text, f"I wrote the {kind} about {topic}.")
        return self._safely(action)

    def forget(self):
        """The text was changed some other way, so what was typed can no longer be erased by counting."""
        self._last = None

    def undo_step(self, args, result):
        """How to take back what a typing tool has just typed, or None when it typed nothing."""
        last = dict(self._last or {})
        if not last or not (isinstance(result, dict) and result.get("verified")):
            return None

        def restore():
            window = self._window()
            if window["handle"] != last["handle"] or _bare(window["title"]) != last["title"]:
                raise RuntimeError("that window is not in front any more")
            self._erase_keys(window["handle"], len(last["text"]), *self._events)
            self._last = None
            return True
        size = len(last["text"])
        return (f"the {size} character{'s' if size != 1 else ''} I typed", restore)

    def delete_typed(self):
        def action():
            if not self._last:
                return _result("There is nothing of mine to delete.", False)
            window = self._window()
            if not self._previous(window):
                return _result("You are in a different window or document from the one I typed in, "
                               "so I did not delete anything.", False)
            if reason := self._refuse_if():
                return _result(str(reason), False)
            text, self._last = self._last["text"], None
            self._erase_keys(window["handle"], len(text), *self._events)
            return _result("Deleted what I last typed.")
        return self._safely(action)

    def save_file(self):
        def action():
            window = self._window()
            handle, before = window["handle"], window["title"]
            mine = bool(self._previous(window))
            self._press(handle, "ctrl+s")
            waited = 0.0
            while True:
                now = self._target()
                dialog = self._popup(handle) or (now["title"] if now["handle"] != handle else "")
                if re.search(r"\bsave\b", dialog, re.I):
                    return _result("A Save As box opened. Tell me the file name, or type it yourself.", False)
                saved = now["handle"] == handle and _unsaved(before) and not _unsaved(now["title"])
                if saved or waited >= SAVE_WAIT_SECONDS:
                    break
                self._sleep(0.25)
                waited += 0.25
            if mine and now["handle"] == handle:
                self._last["title"] = _bare(now["title"])
            return _result("Saved." if saved else "I pressed save.", saved)
        return self._safely(action)

    def tools(self):
        s, i = "string", "integer"
        return {
            "write_text": Tool("Type the given words into the window in use.", self.write_text,
                               {"text": s}, ("text",)),
            "write_line": Tool("Type the words as a line; position is first, new or any.", self.write_line,
                               {"text": s, "position": s}, ("text",)),
            "new_line": Tool("Press Enter a number of times.", self.new_line, {"count": i}),
            "blank_lines": Tool("Leave a number of blank lines.", self.blank_lines, {"count": i}),
            "press_tab": Tool("Press Tab a number of times.", self.press_tab, {"count": i}),
            "add_space": Tool("Type spaces.", self.add_space, {"count": i}),
            "compose_text": Tool("Write a paragraph, lines, letter, email body or list about a topic and type it "
                                 "into the window in use.", self.compose_text,
                                 {"kind": s, "topic": s, "lines": i}, ("kind", "topic")),
            "delete_typed": Tool("Erase exactly what was last typed by voice.", self.delete_typed, {}),
            "save_file": Tool("Save the file in the window in use (Ctrl+S).", self.save_file, {}),
        }
