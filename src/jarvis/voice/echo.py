"""Guards against Jarvis hearing itself or acting on speech-recognition noise.

Whisper invents short phrases ("you", "thank you.") on silence, and a laptop microphone also picks up the
speakers. Both would otherwise be treated as commands, so transcripts pass through these checks first.
"""
import re
import time
from collections import deque
from difflib import SequenceMatcher

STOP_WORDS = frozenset({"stop", "cancel", "quiet", "pause", "enough", "shut up", "be quiet", "stop listening"})
# Phrases Whisper commonly emits for silence or background noise.
HALLUCINATIONS = frozenset({
    "you", "thank you", "thanks", "thanks for watching", "thank you for watching", "okay", "ok", "bye",
    "goodbye", "yeah", "yes", "no", "uh", "um", "hmm", "mm", "oh", "so", "the", "i", "and", "he", "you you",
    "see you next time", "subtitles by the amara org community",
})


def _words(text: str) -> list[str]:
    return re.findall(r"[a-z0-9']+", text.lower())


class EchoGuard:
    """Remembers recent speech output and tracks whether the speaker is active."""

    def __init__(self, window: float = 12.0, tail: float = 0.6, keep: int = 5, clock=time.monotonic):
        self.window, self.tail, self._clock = window, tail, clock
        self._spoken: deque[tuple[float, list[str]]] = deque(maxlen=keep)
        self._active = False
        self._ended = float("-inf")

    def remember(self, text: str) -> None:
        if words := _words(text):
            self._spoken.append((self._clock(), words))

    def is_echo(self, text: str) -> bool:
        """True when ``text`` closely matches something Jarvis said within the window."""
        heard, now = _words(text), self._clock()
        joined = " ".join(heard)
        if not heard or joined in STOP_WORDS or joined == "stop dictation":
            return False  # the microphone is closed while Jarvis talks, so these are always the user
        for when, words in self._spoken:
            if now - when > self.window:
                continue
            said = " ".join(words)
            # Whole words only ("copy" is not inside "copied"), and never on the strength of a single word.
            if (len(heard) > 1 and f" {joined} " in f" {said} ") or SequenceMatcher(None, heard, words).ratio() >= 0.6:
                return True
        return False

    def mark_speaking_start(self) -> None:
        self._active = True

    def mark_speaking_end(self) -> None:
        self._active, self._ended = False, self._clock()

    @property
    def speaking(self) -> bool:
        """True while speech plays and for ``tail`` seconds after, while room echo dies away."""
        return self._active or self._clock() - self._ended < self.tail


class Gate:
    """Drops transcripts that are too short, low confidence, or a known hallucination."""

    def __init__(self, min_confidence: float = 0.35, min_words: int = 2):
        self.min_confidence, self.min_words = min_confidence, min_words

    def accept(self, text: str, confidence: float | None = None) -> bool:
        words = _words(text)
        phrase = " ".join(words)
        if not words:
            return False
        if phrase in STOP_WORDS or (len(words) == 1 and words[0] in STOP_WORDS):
            return True
        if confidence is not None and confidence < self.min_confidence:
            return False
        if phrase in HALLUCINATIONS:
            return False
        return len(words) >= self.min_words or _one_word_command(phrase)


def _one_word_command(word: str) -> bool:
    """A single word that is really an order ("copy", "back", "mute") or the wake word itself."""
    from ..agent.commands import match_command, match_front_command
    from ..agent.wake import WAKE_ONLY

    return bool(WAKE_ONLY.fullmatch(word) or match_command(word) or match_front_command(word, 0))
