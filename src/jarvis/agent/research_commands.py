"""Spoken requests to research a topic, and the prompt that turns found sources into slides or sections."""
import re

from ..models.types import Call

_TOPIC = r"(.{2,100}?)"
_RESEARCH = (
    re.compile(r"(?:please )?(?:research|look up|look into|find out about|"
               rf"find (?:some )?(?:facts|information|info) (?:about|on)) {_TOPIC}(?: (?:on|using|from) wikipedia)?",
               re.I),
    re.compile(rf"what does wikipedia say (?:about|on) {_TOPIC}", re.I),
    re.compile(rf"(?:search|check) wikipedia for {_TOPIC}", re.I),
)
DECK_SHAPE = '{"title": "", "subtitle": "", "slides": [{"title": "", "points": ["", ""], "notes": "", "source": 1}]}'
REPORT_SHAPE = '{"title": "", "subtitle": "", "sections": [{"title": "", "text": "", "points": ["", ""], "source": 1}]}'


def match_research(text: str) -> Call | None:
    """A topic to research; a request that also asks for a file is left to the file builders."""
    text = text.strip().rstrip(".!?")
    if re.search(r"\b(?:presentation|slides?|deck|report|document|spreadsheet)\b", text, re.I):
        return None
    for pattern in _RESEARCH:
        if found := pattern.fullmatch(text):
            return Call("direct", "research", {"topic": found[1].strip(" '\"")})
    return None


def outline_prompt(topic: str, sources: list[dict], kind: str = "presentation", count: int = 5) -> str:
    """A prompt that confines the model to the supplied extracts and has it name the source of each entry."""
    if kind not in {"presentation", "document"}:
        raise ValueError("The kind is presentation or document")
    numbered = "\n\n".join(f"[{number}] {s['title']} ({s['url']})\n{s['extract']}"
                           for number, s in enumerate(sources, 1))
    shape = DECK_SHAPE if kind == "presentation" else REPORT_SHAPE
    return (f"Write the content for a {kind} about: {topic}\n"
            "Use ONLY the numbered sources below. Every point must be a fact stated in them, in your own short words. "
            "Do not add statistics, quotes, dates or names that the sources do not contain, and do not use outside "
            "knowledge. Where the sources do not cover something, leave it out.\n"
            "In each entry's \"source\" field put the number of the one source that entry is mainly based on.\n"
            f"Reply with JSON only, no other words, in exactly this shape:\n{shape}\n"
            f"Give up to {count} entries, each with 3 or 4 points of under 12 words.\n\nSOURCES\n{numbered}")
