"""Work on the words the person has selected, with the local model: translate, summarise, explain, fix or reword.

The selected text is copied, sent to the local model only, and the answer is put on the clipboard so that "paste" works;
with ``replace`` it is typed over the selection instead. With nothing selected, the text already on the clipboard is
used. The person's own clipboard is never overwritten by the selected text, only by the answer.
"""
import re
import time

from . import desktop
from .base import Tool
from .text_editing import Clipboard, Keyboard
from .writing import clean_reply

MAX_INPUT = 6000
SPEAK_CHARS = 500
SETTLE_SECONDS = 0.15
REWRITES = {"polite": "more polite", "formal": "more formal", "casual": "more casual", "friendly": "friendlier",
            "shorter": "shorter", "simpler": "simpler and easier to read", "clearer": "clearer"}
PROMPTS = {
    "translate": "Translate the text into {language}. Reply with only the translation.",
    "summarize": "Summarise the text in two or three short sentences. Reply with only the summary.",
    "explain": "Explain what the text means in plain, simple words, in at most four sentences.",
    "fix": "Correct the spelling, grammar and punctuation of the text without changing its meaning or tone. "
           "Reply with only the corrected text.",
    "rewrite": "Rewrite the text to be {style}, keeping its meaning. Reply with only the rewritten text.",
}


class LanguageHelper:
    def __init__(self, compose, keyboard=None, clipboard=None, target=desktop.target_window,
                 typer=desktop.type_unicode, sleep=time.sleep):
        """``compose(prompt) -> str`` asks the local model."""
        self._compose, self.keys, self.clip = compose, keyboard or Keyboard(), clipboard or Clipboard()
        self._target, self._typer, self._sleep = target, typer, sleep

    def _selected(self) -> tuple[str, str]:
        """The selected words and where they came from: "selection" or, failing that, "clipboard"."""
        saved = self.clip.get()
        self.clip.set("")
        self.keys.press("ctrl+c")
        self._sleep(SETTLE_SECONDS)
        chosen = self.clip.get()
        if chosen.strip():
            return chosen, "selection"
        self.clip.set(saved)
        return saved, "clipboard"

    def work_on_text(self, action: str, language: str = "", style: str = "", replace: bool = False):
        action = action.lower().strip()
        if action not in PROMPTS:
            return _say("I can translate, summarise, explain, fix or reword text.", False)
        if action == "translate" and not re.fullmatch(r"[A-Za-z][A-Za-z -]{1,30}", language.strip()):
            return _say("Which language should I translate it into?", False)
        window = self._target()
        text, source = self._selected()
        if not text.strip():
            return _say("Select some text first, then ask me again.", False)
        if len(text) > MAX_INPUT:
            return _say("That is too much text for me to handle in one go. Select less.", False)
        style = REWRITES.get(style.lower().strip(), style.strip() or "clearer")
        prompt = PROMPTS[action].format(language=language.strip().title(), style=style)
        answer = clean_reply(self._compose(f"{prompt}\n\nText:\n{text}"))
        if not answer:
            return _say("The model gave me nothing back. Try again.", False)
        if replace and source == "selection":
            if self._target()["handle"] != window["handle"]:
                return _say("The window changed, so I did not replace anything.", False)
            self._typer(window["handle"], answer)
            return _say("Replaced it: " + answer[:SPEAK_CHARS])
        self.clip.set(answer)
        shown = answer if len(answer) <= SPEAK_CHARS else answer[:SPEAK_CHARS] + "..."
        return _say(f"{shown} (Copied to the clipboard.)")

    def tools(self):
        s, b = "string", "boolean"
        return {"text_help": Tool("Translate, summarise, explain, fix or reword the selected text with the local "
                                  "model; replace=true types the result over the selection.", self.work_on_text,
                                  {"action": s, "language": s, "style": s, "replace": b}, ("action",))}


def _say(text: str, verified: bool = True) -> dict:
    return {"say": text, "verified": verified}
