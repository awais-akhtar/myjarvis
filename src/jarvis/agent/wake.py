"""The wake word and the ways a recogniser tends to mishear it ("Javis", "Jarveer", "Charvis", "Java's")."""
import re
from difflib import SequenceMatcher

NAME = r"(?:j|ch)[ae]r?[rv]+(?:[ie]+[sz]?|e+r|a's|as|ish|us|is)(?:'s)?"
WAKE = re.compile(rf"\b{NAME}\b", re.I)
WAKE_ONLY = re.compile(rf"(?:(?:hey|hi|hello|ok|okay)[, ]+)?{NAME}[,.!? ]*", re.I)
CLOSE_ENOUGH = 0.72


def sounds_like_jarvis(word: str) -> bool:
    """A first word that is not spelled right but is close to the name, as a recogniser often writes it."""
    word = re.sub(r"[^a-z']", "", word.lower())
    return bool(word) and SequenceMatcher(None, word, "jarvis").ratio() >= CLOSE_ENOUGH


def after_wake(transcript: str) -> str:
    """What was said after the wake word, or nothing when the first words are not the name."""
    if match := WAKE.search(transcript[:40]):
        return transcript[match.end():].strip(" ,.!?")
    first = re.match(r"\W*([A-Za-z']+)", transcript)
    if first and sounds_like_jarvis(first[1]):
        return transcript[first.end():].strip(" ,.!?")
    return ""
