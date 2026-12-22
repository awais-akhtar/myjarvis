"""Helps people find the right Jarvis tool by describing what they want in everyday words.

With hundreds of tools nobody can remember them all. This indexes every tool on its name, its description, an optional
example sentence and a table of everyday synonyms ("tip" and "gratuity", "drank" and "water"), then ranks tools for a
question by the similarity of hashed-word vectors plus a bonus for shared keywords. Everything runs on this computer
with numpy; nothing is downloaded or sent anywhere.
"""
import math
import re
import threading
from collections import Counter
from collections.abc import Callable
from typing import NamedTuple

import numpy as np

from ..storage.vector_memory import clean, embed
from .base import Tool

MAX_QUERY = 400  # characters of a question that are looked at; more than that is noise
MAX_SAY = 400  # the longest find_tool answer, so it is short enough to be spoken
THRESHOLD = 0.22  # a combined score below this is not a believable match
SELF_TOOLS = frozenset(["find_tool", "tool_help"])
# "When is john's birthday" looks something up; it is not a request to save a birthday.
QUESTION_WORDS = frozenset(["when", "what", "whats", "who", "where", "which"])
WRITES = frozenset(["add", "log", "set", "save", "make", "start", "new", "clear", "delete", "remove"])
ASKING_PENALTY = 0.5

_WORD = re.compile(r"[a-z0-9]+")
_NOISE = (
    "a an the and or but of to in on at for with from by is are was were be been it its this that these those i me my "
    "you your we our he she they them do does did can could would should will just so as if then than please okay ok "
    "jarvis what whats about which who where how when why any some there here have has had not no yes get got want "
    "need like tell show give let make out up down into onto much many going go i'm im ive i've now today thing "
    "things something stuff really very also too idea work one two three four five six seven eight nine ten twelve "
    "twenty thirty fifty hundred thousand"
)
_STOP = frozenset(_NOISE.split())

# Everyday wording that people use for what a tool is called or described by. Each row is a set of interchangeable
# words or short phrases; a question that uses one of them also looks for the others.
_SYNONYM_ROWS = (
    "tip tipping gratuity gratuities leave service charge restaurant",
    "waiter waitress server tip tipping gratuity",
    "bill cost price charge invoice payment owe due",
    "water drink hydrate hydration drank glass",
    "weight kilos kilograms scale weigh weighed fat lose gain",
    "sleep rest slept bed nap insomnia night",
    "note remember write down jot memo reminder",
    "birthday anniversary born turning",
    "translate language words meaning",
    "port network socket listening",
    "hash checksum verify integrity fingerprint sha md5",
    "printer print printing paper",
    "subscription plan membership recurring netflix spotify monthly",
    "expense spent spend spending purchase bought money paid dollars dollar cash pounds euros",
    "capital letters uppercase upper case shout caps lowercase lower title",
    "body mass index bmi overweight underweight",
    "team teams group groups split divide",
    "hex hexadecimal binary base decimal octal",
    "discount sale off markdown percent",
    "percent percentage proportion share",
    "loan mortgage repayment borrowing instalment",
    "interest compound savings invest growth",
    "salary wage pay income paycheck earn hourly",
    "petrol gas gasoline fuel diesel",
    "distance mile miles kilometre kilometer km",
    "convert conversion change units unit fahrenheit celsius kelvin",
    "age old born birthdate",
    "days countdown until remaining how long",
    "calendar date weekday day week month year",
    "time clock hour minute zone timezone",
    "city cities tokyo london paris york sydney dubai delhi berlin abroad overseas",
    "timer stopwatch lap countdown pomodoro focus",
    "battery charge power laptop charging",
    "disk drive storage space hard full",
    "memory ram programs apps processes running slow eating using hogging hungry",
    "cpu processor cores busy",
    "gpu graphics video card",
    "wifi wi-fi internet network connection online",
    "dns website websites page browser loading",
    "duplicate duplicates repeated same copies",
    "large big biggest huge heavy hogging space",
    "backup copy archive save zip compress",
    "unzip extract decompress archive",
    "pills medication medicine tablet dose tablets took taken",
    "plant plants garden flower fern cactus",
    "calorie calories food ate eaten diet eat kcal",
    "steps walk walking walked pedometer",
    "mood feeling feel happy sad emotion",
    "exercise workout gym training fitness run",
    "heart pulse bpm",
    "random pick choose decide draw lottery chance",
    "list items shopping groceries grocery buy store",
    "checklist todo task tasks steps",
    "journal diary log entry",
    "contact contacts person phone mobile telephone address friend colleague",
    "password secret passcode login",
    "clipboard copied copy paste",
    "aloud loud speak speech voice narrate",
    "owe owes owed owing debt debts lend lent borrow borrowed loaned lending",
    "uptime boot booted reboot rebooted restart restarted since awake running up",
    "screenshot screen capture picture snapshot",
    "image photo picture pic jpg png resolution dimensions big size",
    "shrink resize smaller compress scale",
    "wallpaper background desktop",
    "startup boot starts launch login",
    "usb plugged devices stick drive",
    "email emails mail address",
    "link links url web address website",
    "reading read article long takes",
    "spell spelling letters phonetic alphabet",
    "morse dots dashes",
    "slug url friendly permalink",
    "lorem ipsum placeholder dummy filler",
    "json tidy format pretty",
    "diff compare comparison difference differences",
    "palindrome backwards mirror",
    "anagram scramble rearrange",
    "sort order alphabetical alphabetically arrange",
    "number count total sum add",
    "average mean typical",
    "prime divisible factor",
    "roman numeral numerals",
    "zodiac star sign horoscope",
    "moon lunar phase",
    "easter holiday",
    "warranty guarantee expires expiring expire run out ends ending ran",
    "car vehicle fuel service serviced mileage",
    "inventory belongings stuff things owned home",
    "bookmark favourite favorite saved page",
    "gratitude grateful thankful thanks",
    "recipe cooking cook baking cups grams ounces spoons",
    "scale servings portions serving double halve",
    "weather wind chill cold temperature",
    "working business office workdays weekdays",
    "meal dinner lunch breakfast snack restaurant eat food",
    "breathing calm relax anxiety stress breathe",
    "stretch desk break posture",
    "service windows restart stopped",
    "error errors crash crashed problem problems failure stopped broke broken",
    "folder directory folders",
    "file files document documents",
    "temp temporary junk cache clean cleanup",
    "delete remove erase clear wipe",
    "environment variable variables setting",
    "unix timestamp epoch",
    "gcd lcm divisor multiple common",
    "pace speed running run ran jog jogging fast mile",
    "grade score mark exam test needed final",
    "paper a4 sheet page size",
    "colour color hue rgb hex shade",
    "dice die roll gamble game",
    "coin flip heads tails toss",
    "affirmation positive encouragement kind motivation",
    "proverb saying quote wisdom",
    "summary summarise summarize recap report status remind check total daily so far today",
    "log logged record took taken saved add",
    "offset later ahead future plus from now after away",
)

_ROWS = [row.split() for row in _SYNONYM_ROWS]

def _words(text: str) -> list[str]:
    return text.split()


# Name words that sort a tool into a browsing group when no categories are given.
_GROUP_WORDS = {
    "Money and maths": _words(
        "percent discount tip loan interest salary hourly fuel savings expense subscription bill "
        "split calculate sum average median gcd prime factorial roman base number numbers grade "
        "add_percent min_max"),
    "Dates and time": _words(
        "date days day time week business easter moon zodiac leap age birthday unix countdown "
        "stopwatch pomodoro world year"),
    "Health and wellbeing": _words(
        "water sleep weight steps mood calorie exercise bmi bmr heart pace medication breathing "
        "workout stretch affirmation gratitude"),
    "Text and words": _words(
        "text case reverse slugify acronym lines extract word palindrome anagram reading diff json "
        "nato morse base64 url hash lorem clipboard read"),
    "Files and folders": _words(
        "file files folder folders zip unzip backup empty compare duplicate recent_files large csv "
        "count organise preview"),
    "Computer and system": _words(
        "battery disk top close network ping uptime temp service explorer startup port cpu memory gpu "
        "printers windows scheduled usb env flush recent_errors accessibility"),
    "Notes and records": _words(
        "note contact birthday bookmark warranty inventory car lend journal snippet shopping "
        "checklist plant decide"),
    "Fun and decisions": _words(
        "flip roll pick random magic rock secret shuffle meal proverb decide"),
    "Pictures and screen": _words(
        "screenshot window image images pointer wallpaper convert color paper"),
}


def _stem(word: str) -> str:
    """A rough root so that "drinks", "drank-ing" style variants and plurals compare equal; not a real stemmer."""
    if len(word) > 4 and word.endswith("ies"):
        word = word[:-3] + "y"
    else:
        for suffix in ("ing", "ed", "es", "s"):
            if len(word) > len(suffix) + 3 and word.endswith(suffix):
                word = word[:-len(suffix)]
                break
    if len(word) > 4 and word.endswith("e"):
        word = word[:-1]
    if len(word) > 3 and word.endswith("y"):
        word = word[:-1] + "i"
    return word


def _tokens(text: str) -> list[str]:
    """Meaningful stemmed words of a text, with filler words removed."""
    words = _WORD.findall(clean(text).lower().replace("'", ""))
    return [_stem(w) for w in words if w not in _STOP and not w.isdigit()]


def _build_synonyms() -> dict:
    singles = {}
    for row in _ROWS:
        for word in row:
            singles.setdefault(_stem(word), set()).update(_stem(other) for other in row if other != word)
    return singles


_SYNONYMS = _build_synonyms()


def _spoken(name: str) -> str:
    return name.replace("_", " ")


def _first_sentence(text: str) -> str:
    text = " ".join(str(text).split())
    match = re.search(r"[.;!?](?:\s|$)", text)
    return text[:match.start() + 1] if match else text


class _Entry:
    __slots__ = ("name", "tokens", "name_tokens", "vector", "description", "example", "asks")

    def __init__(self, name: str, tool, example: str):
        self.name = name
        self.description = " ".join(str(getattr(tool, "description", "") or "").split())
        self.example = " ".join(str(example or "").split())
        approval = getattr(tool, "approval", False)
        self.asks = "yes" if approval is True else "maybe" if callable(approval) else ""
        self.name_tokens = _tokens(_spoken(name))
        self.tokens = Counter(self.name_tokens * 2 + _tokens(self.description) + _tokens(self.example))
        text = f"{_spoken(name)} {_spoken(name)} {self.description} {self.example}"
        self.vector = embed(text)


class _Index(NamedTuple):
    """Everything a search reads, swapped as one piece so no search sees half an old index and half a new one."""
    entries: list
    matrix: np.ndarray
    idf: dict


class ToolFinder:
    """Finds tools by everyday description and lets people browse them by topic."""

    def __init__(self, get_tools: Callable[[], dict], get_examples: Callable[[], dict] | None = None,
                 categories: dict | None = None):
        self._get_tools = get_tools
        self._get_examples = get_examples
        self._categories = categories
        self._lock = threading.RLock()
        self._key = None
        self._index = _Index([], np.zeros((0, 1), dtype="float32"), {})

    # ---- index -------------------------------------------------------------------------------------------------

    def _snapshot(self) -> tuple[dict, dict]:
        try:
            tools = dict(self._get_tools() or {})
        except Exception:
            tools = {}
        examples = {}
        if self._get_examples:
            try:
                examples = dict(self._get_examples() or {})
            except Exception:
                examples = {}
        return {n: t for n, t in tools.items() if isinstance(n, str) and n not in SELF_TOOLS}, examples

    def _ensure(self) -> _Index:
        tools, examples = self._snapshot()
        key = (frozenset(tools), frozenset(examples))
        with self._lock:
            if key != self._key:
                entries = [_Entry(n, t, examples.get(n, "")) for n, t in sorted(tools.items())]
                documents = Counter(token for e in entries for token in set(e.tokens))
                total = len(entries) or 1
                idf = {t: math.log(1 + total / count) for t, count in documents.items()}
                matrix = np.array([e.vector for e in entries], dtype="float32") if entries else np.zeros((0, 1))
                self._index, self._key = _Index(entries, matrix, idf), key
            return self._index

    # ---- ranking -----------------------------------------------------------------------------------------------

    def _candidates(self, query: str) -> list[dict[str, float]]:
        """For each meaningful word of the question, the words that would satisfy it: itself, then its synonyms."""
        result = []
        for token in dict.fromkeys(_tokens(query)):
            options = {token: 1.0}
            for other in sorted(_SYNONYMS.get(token, ())):
                options.setdefault(other, 0.6)
            result.append(options)
        return result

    def _score(self, query: str) -> list[tuple[float, _Entry]]:
        entries, matrix, idf = self._ensure()
        candidates = self._candidates(query)
        if not entries or not candidates:
            return []
        extras = " ".join(t for options in candidates for t in options if options[t] < 1.0)
        probe = embed(query) + 0.5 * embed(extras)
        if not probe.any():
            return []
        cosine = matrix @ (probe / float(np.linalg.norm(probe)))
        ceiling = math.log(1 + len(entries))
        asking = query.lower().split()[0] in QUESTION_WORDS if query.split() else False

        def weight(token: str) -> float:
            return idf.get(token, ceiling)

        # Each word of the question is satisfied once, by its best match, so a word with many synonyms cannot
        # drown out the rest of the question.
        worth = [weight(next(iter(options))) for options in candidates]
        total = sum(worth) or 1.0
        scored = []
        for entry, cos in zip(entries, cosine, strict=True):
            hit = named = 0.0
            for options, value in zip(candidates, worth, strict=True):
                hit += max((min(value, weight(t)) * w for t, w in options.items() if t in entry.tokens), default=0.0)
                named += max((min(value, weight(t)) * w for t, w in options.items() if t in entry.name_tokens),
                             default=0.0)
            score = float(cos) * 0.5 + 0.55 * hit / total + 0.25 * named / total
            if asking and entry.name_tokens and not WRITES.isdisjoint(entry.name_tokens):
                score -= ASKING_PENALTY
            scored.append((score, entry))
        scored.sort(key=lambda pair: (-pair[0], pair[1].name))
        return scored

    def search(self, query: str, limit: int = 3) -> list[tuple[str, float]]:
        """Tool names with their scores, best first; empty when nothing is a believable match."""
        query = clean(str(query))[:MAX_QUERY]
        scored = self._score(query)
        return [(e.name, s) for s, e in scored[:limit] if s >= THRESHOLD]

    # ---- spoken answers ----------------------------------------------------------------------------------------

    @staticmethod
    def _line(entry: _Entry, detail: int) -> str:
        text = f"{_spoken(entry.name)}: "
        description = entry.description if detail >= 2 else _first_sentence(entry.description)
        if detail < 1:
            description = description[:60].rstrip()
        text += description.rstrip(".") + "."
        if entry.asks == "yes":
            text += " Asks first."
        elif entry.asks == "maybe":
            text += " May ask first."
        if entry.example and detail >= 1:
            example = entry.example.strip().strip("'\"")
            text += f" Say: '{example}'"
        return text

    def find_tool(self, query: str = "") -> dict:
        if not isinstance(query, str):
            query = str(query)
        query = clean(query)
        if not query.strip():
            raise ValueError("Tell me what you want to do, such as 'work out a tip' or 'which program uses a port'.")
        query = query.strip()[:MAX_QUERY]
        found = self._score(query)
        best = [(s, e) for s, e in found[:3] if s >= THRESHOLD]
        if not best:
            return {"say": "I could not find a tool for that. Try describing the job in other words, "
                           "or ask what tools there are.", "verified": False}
        for detail in (2, 1, 0):
            say = " ".join(self._line(e, detail) for _, e in best)
            if len(say) <= MAX_SAY:
                break
        else:
            say = say[:MAX_SAY - 3].rstrip() + "..."
        return {"say": say, "verified": True}

    # ---- browsing ----------------------------------------------------------------------------------------------

    def _groups(self) -> dict[str, list[str]]:
        names = [e.name for e in self._ensure().entries]
        if self._categories:
            known = set(names)
            groups = {c: [n for n in members if n in known] for c, members in self._categories.items()}
            return {c: m for c, m in groups.items() if m}
        groups: dict[str, list[str]] = {}
        for name in names:
            words = set(name.split("_"))
            label = next((g for g, keys in _GROUP_WORDS.items() if words & set(keys) or name in keys), "Other")
            groups.setdefault(label, []).append(name)
        return groups

    def tool_help(self, topic: str = "") -> dict:
        topic = " ".join(clean(str(topic or "")).split())[:MAX_QUERY]
        groups = self._groups()
        count = sum(len(m) for m in groups.values())
        if not count:
            return {"say": "I do not have any tools registered yet.", "verified": False}
        if not topic:
            listing = ", ".join(f"{c} {len(m)}" for c, m in sorted(groups.items(), key=lambda kv: -len(kv[1])))
            say = f"I have {count} tools. Groups: {listing}. Ask 'what tools for' a topic, or describe what you want."
            return {"say": say[:500], "verified": True}
        words = set(_tokens(topic))
        best, best_hits = None, 0
        for label in groups:
            label_words = set(_tokens(label))
            hits = len(words & label_words) + (2 if topic.lower() == label.lower() else 0)
            if hits > best_hits:
                best, best_hits = label, hits
        if best:
            members = groups[best]
            names = ", ".join(_spoken(n) for n in members[:8])
            more = f", and {len(members) - 8} more" if len(members) > 8 else ""
            return {"say": f"{best}, {len(members)} tools: {names}{more}.", "verified": True}
        found = self.search(topic, limit=8)
        if not found:
            return {"say": f"I found no tools about {topic[:60]}. Try other words, or ask for the groups.",
                    "verified": False}
        names = ", ".join(_spoken(n) for n, _ in found)
        return {"say": f"Best matches for {topic[:60]}: {names}.", "verified": True}

    def tools(self) -> dict:
        return {
            "find_tool": Tool("Find which Jarvis tool does a job, from an everyday description such as 'work out "
                              "a tip'.", self.find_tool, {"query": "string"}, ("query",)),
            "tool_help": Tool("Say how many tools Jarvis has and what groups they fall into, or list the tools "
                              "for one topic.", self.tool_help, {"topic": "string"}),
        }
