"""Quick text jobs on what was said or what is on the clipboard: case, sorting, cleaning, encoding, counting, comparing.

Every tool takes ``text``; when it is empty the copied text is used. A long result is also copied back, so it can be
pasted. Hashing and encoding happen on this computer; nothing is sent anywhere.
"""

from __future__ import annotations

import base64
import difflib
import hashlib
import json
import re
import unicodedata
import urllib.parse
from collections import Counter

from .base import Tool
from .daily_common import NUMBER_TEXT, no, plural, reply, shorten, whole

S = "string"
LONG = 160
MORSE = {
    "a": ".-",
    "b": "-...",
    "c": "-.-.",
    "d": "-..",
    "e": ".",
    "f": "..-.",
    "g": "--.",
    "h": "....",
    "i": "..",
    "j": ".---",
    "k": "-.-",
    "l": ".-..",
    "m": "--",
    "n": "-.",
    "o": "---",
    "p": ".--.",
    "q": "--.-",
    "r": ".-.",
    "s": "...",
    "t": "-",
    "u": "..-",
    "v": "...-",
    "w": ".--",
    "x": "-..-",
    "y": "-.--",
    "z": "--..",
    "0": "-----",
    "1": ".----",
    "2": "..---",
    "3": "...--",
    "4": "....-",
    "5": ".....",
    "6": "-....",
    "7": "--...",
    "8": "---..",
    "9": "----.",
}
_NATO_WORDS = (
    "Alfa Bravo Charlie Delta Echo Foxtrot Golf Hotel India Juliett Kilo Lima Mike November Oscar Papa Quebec Romeo "
    "Sierra Tango Uniform Victor Whiskey X-ray Yankee Zulu"
)
NATO = dict(zip("abcdefghijklmnopqrstuvwxyz", _NATO_WORDS.split(), strict=True))
_LOREM_TEXT = (
    "lorem ipsum dolor sit amet consectetur adipiscing elit sed do eiusmod tempor incididunt ut labore et dolore "
    "magna aliqua ut enim ad minim veniam quis nostrud exercitation ullamco laboris nisi ut aliquip ex ea commodo "
    "consequat"
)
LOREM = _LOREM_TEXT.split()
# an address is at most 64 characters before the @, and may not start in the middle of a longer run of such characters
EMAIL = r"(?<![\w.+-])[\w.+-]{1,64}@[\w-]{1,63}(?:\.[\w-]{1,63}){1,8}"
# a date or a range such as 2026-03-14 or 5-10 is one item; a minus counts only when nothing runs into it
_PART = r"\d{1,12}(?:[.,]\d{1,12}){0,2}"
NUMBER_ITEM = rf"{_PART}(?:[-/]{_PART}){{1,3}}|(?:(?<![\w-])-)?(?:{NUMBER_TEXT})"
ALGORITHMS = {"sha256", "sha1", "md5", "sha512"}
READING_WPM, SPEAKING_WPM = 230, 130
MAX_TEXT = 200_000


class TextSkills:
    ACTIONS: set[str] = set()

    def __init__(self, clipboard=None, copy=None):
        self._clipboard, self._copy = clipboard, copy

    def _text(self, text: str) -> str:
        said = text or self._copied()
        if not said.strip():
            raise ValueError("There is no text. Copy some first, or say it")
        # a lone surrogate (half an emoji) cannot be encoded, so it becomes a question mark
        return said[:MAX_TEXT].encode("utf-8", "replace").decode("utf-8")

    def _copied(self) -> str:
        try:
            copied = self._clipboard() if self._clipboard else ""
        except Exception:  # a clipboard that cannot be read is the same as an empty one
            return ""
        return copied if isinstance(copied, str) else ""

    def _answer(self, result: str, lead: str = ""):
        """Short results are spoken; long ones are spoken in part and copied whole."""
        if len(result) <= LONG or self._copy is None:
            return reply(f"{lead}{result}")
        try:
            self._copy(result)
        except Exception:  # the clipboard is busy or unavailable; say so instead of claiming it was copied
            return reply(f"{lead}{result[:LONG].rstrip()}... I could not copy the rest.")
        return reply(f"{lead}{result[:LONG].rstrip()}... The whole result is copied.")

    # ---- case and shape
    def change_case(self, case: str, text: str = ""):
        t, kind = self._text(text), str(case).strip().lower()
        converted = {
            "upper": t.upper(),
            "uppercase": t.upper(),
            "lower": t.lower(),
            "lowercase": t.lower(),
            "title": re.sub(r"(?<![\w'’])[^\W\d_][\w'’]*", lambda m: m[0][0].upper() + m[0][1:].lower(), t),
            "sentence": re.sub(r"(^|[.!?]\s+)([a-z])", lambda m: m[1] + m[2].upper(), t.lower()),
            "swap": t.swapcase(),
        }.get(kind)
        if converted is None:
            return no("Choose upper, lower, title, sentence or swap case.")
        return self._answer(converted)

    def reverse_text(self, text: str = ""):
        return self._answer(self._text(text)[::-1])

    def slugify(self, text: str = ""):
        plain = unicodedata.normalize("NFKD", self._text(text)).encode("ascii", "ignore").decode()
        return self._answer(re.sub(r"[^a-z0-9]+", "-", plain.lower()).strip("-"))

    def acronym_of(self, text: str = ""):
        words = re.findall(r"[A-Za-z0-9]+", self._text(text))
        return reply("The acronym is " + "".join(w[0].upper() for w in words) + ".")

    # ---- lines
    def sort_lines(self, text: str = "", order: str = "a-z"):
        lines = [x for x in self._text(text).splitlines() if x.strip()]
        out = sorted(lines, key=str.casefold, reverse=str(order).lower() in ("z-a", "descending", "reverse"))
        return self._answer("\n".join(out), f"Sorted {plural(len(out), 'line')}. ")

    def dedupe_lines(self, text: str = ""):
        seen, out = set(), []
        lines = self._text(text).splitlines()
        for line in lines:
            if line.strip().casefold() not in seen:
                seen.add(line.strip().casefold())
                out.append(line)
        return self._answer("\n".join(out), f"Removed {plural(len(lines) - len(out), 'repeated line')}. ")

    def number_lines(self, text: str = ""):
        lines = self._text(text).splitlines()
        return self._answer(
            "\n".join(f"{n}. {line}" for n, line in enumerate(lines, 1)), f"Numbered {plural(len(lines), 'line')}. "
        )

    # ---- finding things
    def extract_emails(self, text: str = ""):
        found = list(dict.fromkeys(re.findall(EMAIL, self._text(text))))
        return (
            self._answer(", ".join(found), f"{plural(len(found), 'email address', 'email addresses')}: ")
            if found
            else reply("I found no email addresses.")
        )

    def extract_urls(self, text: str = ""):
        found = list(dict.fromkeys(u.rstrip(".,);") for u in re.findall(r"https?://\S+|www\.\S+", self._text(text))))
        if not found:
            return reply("I found no links.")
        return self._answer(", ".join(found), f"{plural(len(found), 'link')}: ")

    def extract_numbers(self, text: str = ""):
        found = [n.rstrip(",.") for n in re.findall(NUMBER_ITEM, self._text(text))]
        return (
            self._answer(", ".join(found), f"{plural(len(found), 'number')}: ")
            if found
            else reply("I found no numbers.")
        )

    def word_frequency(self, text: str = "", top: str = "5"):
        words = [w for w in re.findall(r"[a-z']{3,}", self._text(text).lower())]
        count = Counter(words).most_common(whole(top, 5, 1, 20))
        return (
            reply("Most used: " + ", ".join(f"{shorten(w, 30)} {plural(n, 'time')}" for w, n in count) + ".")
            if count
            else reply("No words found.")
        )

    # ---- checks
    def palindrome_check(self, text: str = ""):
        t = self._text(text)
        letters = re.sub(r"[^a-z0-9]", "", t.lower())
        return reply(f'"{t.strip()[:60]}" {"is" if letters and letters == letters[::-1] else "is not"} a palindrome.')

    def anagram_check(self, first: str, second: str):
        clean = lambda s: sorted(re.sub(r"[^a-z0-9]", "", str(s or "").lower()))  # noqa: E731
        return reply(f"They {'are' if clean(first) == clean(second) and clean(first) else 'are not'} anagrams.")

    def reading_time(self, text: str = ""):
        n = len(self._text(text).split())
        return reply(
            f"{plural(n, 'word')} take{'s' if n == 1 else ''} about "
            f"{max(1, round(n / READING_WPM))} minute(s) to read and "
            f"{max(1, round(n / SPEAKING_WPM))} to say aloud."
        )

    def text_diff(self, first: str, second: str):
        a, b = str(first or "").split(), str(second or "").split()
        changes = [
            f"{tag} '{shorten(' '.join(a[i1:i2]), 40)}' -> '{shorten(' '.join(b[j1:j2]), 40)}'"
            for tag, i1, i2, j1, j2 in difflib.SequenceMatcher(None, a, b).get_opcodes()
            if tag != "equal"
        ]
        return reply(
            "They are the same."
            if not changes
            else f"{plural(len(changes), 'difference')}: " + "; ".join(changes[:6]) + "."
        )

    def json_check(self, text: str = ""):
        t = self._text(text)
        try:
            data = json.loads(t)
        except json.JSONDecodeError as error:
            return no(f"That is not valid JSON: {error.msg} at line {error.lineno}, column {error.colno}.")
        except RecursionError:
            return no("That JSON is nested too deeply for me to read.")
        kind = (
            f"an object with {len(data)} key{'s' if len(data) != 1 else ''}"
            if isinstance(data, dict)
            else ("a list of " + plural(len(data), "item") if isinstance(data, list) else "a single value")
        )
        if not self._copy:
            return reply(f"Valid JSON: {kind}.")
        try:
            self._copy(json.dumps(data, indent=2, ensure_ascii=False))
        except RecursionError:
            return reply(f"Valid JSON: {kind}, but it is too deeply nested to tidy.")
        return reply(f"Valid JSON: {kind}. The tidy version is copied.")

    # ---- encodings
    def nato_spell(self, text: str = ""):
        words = [NATO.get(c, c.upper()) for c in self._text(text).lower() if not c.isspace()]
        return self._answer(" ".join(words))

    def morse_code(self, text: str = "", direction: str = ""):
        t = self._text(text).strip()
        said = str(direction or "").strip().lower()
        decode = said.startswith("dec") or (not said.startswith("enc") and bool(re.fullmatch(r"[.\-/\s]+", t)))
        if decode:
            back = {v: k for k, v in MORSE.items()}
            return self._answer(" ".join("".join(back.get(c, "?") for c in w.split()) for w in t.split("/")))
        spaced = re.sub(r"\s+", "/", t.lower())
        coded = " ".join(MORSE.get(c, "/") for c in spaced if c == "/" or c in MORSE)
        if not coded.replace("/", "").strip():
            return no("There is nothing there I can write in Morse; it knows letters and digits.")
        return self._answer(coded)

    def base64_text(self, text: str = "", direction: str = "encode"):
        t = self._text(text)
        if str(direction).lower().startswith("dec"):
            try:
                return self._answer(base64.b64decode(t.strip(), validate=True).decode("utf-8"))
            except (ValueError, UnicodeDecodeError):
                return no("That is not valid base 64 text.")
        return self._answer(base64.b64encode(t.encode()).decode())

    def url_encode_text(self, text: str = "", direction: str = "encode"):
        t = self._text(text)
        return self._answer(
            urllib.parse.unquote(t) if str(direction).lower().startswith("dec") else urllib.parse.quote(t, safe="")
        )

    def hash_text(self, text: str = "", algorithm: str = "sha256"):
        kind = (algorithm or "sha256").lower().replace("-", "")
        if kind not in ALGORITHMS:
            return no("Use sha256, sha1, md5 or sha512.")
        return self._answer(hashlib.new(kind, self._text(text).encode()).hexdigest(), f"{kind.upper()}: ")

    def lorem_ipsum(self, words: str = "30"):
        n = whole(words, 30, 1, 500)
        text = " ".join(LOREM[i % len(LOREM)] for i in range(n)).capitalize() + "."
        return self._answer(text)

    def tools(self):
        spec = {
            "change_case": (
                "Change text to upper, lower, title, sentence or swapped case.",
                self.change_case,
                ["case", "text"],
                1,
            ),
            "reverse_text": ("Reverse text.", self.reverse_text, ["text"], 0),
            "slugify": ("Turn text into a web-address slug.", self.slugify, ["text"], 0),
            "acronym_of": ("The acronym of a phrase.", self.acronym_of, ["text"], 0),
            "sort_lines": ("Sort lines of text; order a-z or z-a.", self.sort_lines, ["text", "order"], 0),
            "dedupe_lines": ("Remove repeated lines.", self.dedupe_lines, ["text"], 0),
            "number_lines": ("Number each line.", self.number_lines, ["text"], 0),
            "extract_emails": ("Find email addresses in text.", self.extract_emails, ["text"], 0),
            "extract_urls": ("Find links in text.", self.extract_urls, ["text"], 0),
            "extract_numbers": ("Find numbers in text.", self.extract_numbers, ["text"], 0),
            "word_frequency": ("The most used words in text.", self.word_frequency, ["text", "top"], 0),
            "palindrome_check": ("Whether text reads the same backwards.", self.palindrome_check, ["text"], 0),
            "anagram_check": ("Whether two phrases are anagrams.", self.anagram_check, ["first", "second"], 2),
            "reading_time": ("How long text takes to read.", self.reading_time, ["text"], 0),
            "text_diff": ("The differences between two texts.", self.text_diff, ["first", "second"], 2),
            "json_check": ("Check JSON and copy it tidied.", self.json_check, ["text"], 0),
            "nato_spell": ("Spell out text with the phonetic alphabet.", self.nato_spell, ["text"], 0),
            "morse_code": ("Convert text to or from Morse code.", self.morse_code, ["text", "direction"], 0),
            "base64_text": ("Encode or decode base 64 text.", self.base64_text, ["text", "direction"], 0),
            "url_encode_text": (
                "Encode or decode text for a web address.",
                self.url_encode_text,
                ["text", "direction"],
                0,
            ),
            "hash_text": ("Checksum of text: sha256, sha1, md5 or sha512.", self.hash_text, ["text", "algorithm"], 0),
            "lorem_ipsum": ("Placeholder text of some number of words.", self.lorem_ipsum, ["words"], 0),
        }
        return {
            name: Tool(text, function, {f: S for f in fields}, tuple(fields[:required]))
            for name, (text, function, fields, required) in spec.items()
        }
