"""Dictation mode: spoken text and spoken punctuation become typed text in the focused window.

Speech recognition returns words, not symbols, so "hello comma how are you question mark" must be turned into
"Hello, how are you?" here. Only what the user said is ever typed. Two guards sit outside the text rules: a
``refuse_if`` hook (the caller wires it to a password-field check) is asked before every keystroke, and no
"select all and delete" is offered because one misheard phrase could destroy a whole document; "delete that" only
erases what this session typed, by counting the characters of each chunk.
"""
import re

# phrase -> (kind, text). Kinds: "close" attaches to the previous word, "open" attaches to the next,
# "join" attaches on both sides, "break" ends a line, "end" is sentence punctuation (next word is capitalised).
_SYMBOLS = {
    "comma": ("close", ","), "full stop": ("end", "."), "period": ("end", "."), "question mark": ("end", "?"),
    "exclamation mark": ("end", "!"), "exclamation point": ("end", "!"), "colon": ("close", ":"),
    "semicolon": ("close", ";"), "semi colon": ("close", ";"), "new line": ("break", "\n"),
    "new paragraph": ("break", "\n\n"), "open bracket": ("open", "("), "close bracket": ("close", ")"),
    "open quote": ("open", '"'), "close quote": ("close", '"'), "dash": ("free", "-"), "hyphen": ("join", "-"),
    "apostrophe": ("join", "'"), "at sign": ("free", "@"), "hashtag": ("open", "#"),
    "percent sign": ("close", "%"),
}
_PHRASES = sorted(_SYMBOLS, key=lambda phrase: -len(phrase.split()))
_ERASE = {"delete that", "scratch that"}
_UNSUPPORTED = {"select all and delete", "select all and delete that"}
UNSUPPORTED_SAY = "I do not support select all and delete in dictation; use delete that for the last phrase."


def _tokens(transcript: str) -> list[tuple[str, str]]:
    """Spoken words and symbols in order, as (kind, text); plain words have kind "word"."""
    words, out, i = transcript.replace(",", " ").split(), [], 0
    # The recogniser may already have added its own commas and full stops; they are dropped so the spoken
    # symbol, not the guess, decides punctuation.
    words = [w.strip(".?!;:") or w for w in words]
    while i < len(words):
        for phrase in _PHRASES:
            size = len(phrase.split())
            if " ".join(w.lower() for w in words[i:i + size]) == phrase:
                out.append(_SYMBOLS[phrase])
                i += size
                break
        else:
            out.append(("word", words[i]))
            i += 1
    return out


class Dictation:
    def __init__(self, typer, erase=None, refuse_if=None):
        """``typer(text)`` types; ``erase(count)`` sends that many backspaces; ``refuse_if()`` returns a reason."""
        self._typer, self._erase, self._refuse_if = typer, erase, refuse_if
        self.active = False
        self._chunks: list[int] = []
        self._last = ""  # last typed character: whether anything precedes the next chunk
        self._glue = False  # the next word attaches without a space (after "(" or a new line)
        self._capitalise = True

    def start(self):
        self.active, self._chunks, self._last, self._capitalise, self._glue = True, [], "", True, False
        return {"say": "Dictation on. Say stop dictation to finish.", "verified": True}

    def stop(self):
        self.active = False
        return {"say": "Dictation off.", "verified": True}

    def _render(self, transcript: str) -> tuple[str, bool, bool]:
        """Text for one transcript, plus whether the next word starts a sentence."""
        text, glue, cap = "", self._glue, self._capitalise
        for kind, value in _tokens(transcript):
            if kind == "word":
                word = re.sub(r"^i(?=$|')", "I", value, flags=re.I)
                word = word[0].upper() + word[1:] if cap else word
                text += ("" if glue or not (text or self._last) else " ") + word
                glue = cap = False
                continue
            space = kind in {"open", "free"} and bool(text or self._last) and not glue
            text += (" " if space else "") + value
            glue = kind in {"open", "join", "break"} or (kind == "free" and value == "@")
            cap = kind in {"end", "break"} or (cap and kind == "open")
        return text, cap, glue

    def process(self, transcript: str) -> str:
        """Handle one transcript while dictation is on; returns what to say (empty when text was typed)."""
        spoken = re.sub(r"[^\w' ]", "", transcript.lower()).strip()
        if not self.active:
            return ""
        if spoken == "stop dictation":
            return self.stop()["say"]
        if spoken in _UNSUPPORTED:
            return UNSUPPORTED_SAY
        if spoken in _ERASE:
            if not self._chunks:
                return "There is nothing to delete."
            if not self._erase:
                return "I cannot send backspaces in this setup."
            count = self._chunks.pop()
            self._erase(count)
            self._last, self._glue = "", False
            return "Deleted."
        if reason := self._refuse_if and self._refuse_if():
            return str(reason) if reason is not True else "I will not type into this field."
        text, cap, glue = self._render(transcript)
        if not text:
            return ""
        self._typer(text)
        self._chunks.append(len(text))
        self._last, self._capitalise, self._glue = text[-1], cap, glue
        return ""
