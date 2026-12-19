""""Make a presentation about X": read the request by rules, let the local model draft words, build the file."""
import json
import re
from typing import NamedTuple

from ..models.types import Call
from ..tools.office import STYLES
from .research_commands import outline_prompt

DEFAULT_SLIDES = 6
_STYLE = "|".join(STYLES)
_MAKE = r"(?:(?:please )?(?:make|create|build|prepare|design|write)(?: me)?(?: a| an)? )"
_SAVE = r"(?:,? (?:and )?(?:save|keep) (?:it )?as (?P<path>[\w./\\-]+\.(?:pptx|docx|xlsx)))?"
_NO_PICTURES = re.compile(r"\b(?:without|no) (?:any )?(?:images?|pictures?|photos?)\b", re.I)
_PICTURE_WORDS = re.compile(r",? (?:and )?(?:with|without|no|add|use|using|including) (?:(?:some|any|relevant|web) )*"
                            r"(?:images?|pictures?|photos?)(?: from (?:the )?(?:web|internet))?", re.I)
_WITH_SOURCES = re.compile(r",? (?:and )?(?:with|including|add|using) (?:cited |real )?"
                           r"(?:sources|citations|references)\b"
                           r"|,? (?:with )?cited\b", re.I)
_DECK = re.compile(
    rf"{_MAKE}(?:(?P<count>\d{{1,2}})[- ]slides? )?(?:(?P<style>{_STYLE}) )?(?:full )?(?:power ?point )?"
    rf"(?:presentation|slide ?show|slide deck|deck) (?:about|on) (?P<topic>.+?)"
    rf"(?: (?:in|with) (?:a |the )?(?P<style2>{_STYLE}) (?:style|theme))?{_SAVE}", re.I)
_REPORT = re.compile(
    rf"{_MAKE}(?:(?P<style>{_STYLE}) )?(?:word )?(?:report|document|proposal) (?:about|on) (?P<topic>.+?)"
    rf"(?: (?:in|with) (?:a |the )?(?P<style2>{_STYLE}) (?:style|theme))?{_SAVE}", re.I)
_SHEET = re.compile(
    rf"{_MAKE}(?:excel )?(?:spreadsheet|sheet|table|chart) (?:of|for|with) (?P<items>[^:]+?: )?"
    rf"(?P<pairs>[^,:]+? \d[\d.]*(?:\s*(?:,|and)\s*[^,:]+? \d[\d.]*)+){_SAVE}", re.I)
PROMPT = ("Write the content for a {kind} about: {topic}\n"
          "Reply with JSON only, no other words, in exactly this shape:\n{shape}\n"
          "Give {count} entries, each with 3 or 4 short factual points of under 12 words. "
          "Do not invent statistics, quotes or names. An image field is two plain words naming a photo to show.")
DECK_SHAPE = '{"title": "", "subtitle": "", "slides": [{"title": "", "points": ["", ""], "notes": "", "image": ""}]}'
REPORT_SHAPE = '{"title": "", "subtitle": "", "sections": [{"title": "", "text": "", "points": ["", ""]}]}'


class Job(NamedTuple):
    kind: str  # presentation, document or spreadsheet
    topic: str
    style: str
    count: int
    path: str
    pictures: bool = True
    sources: bool = False


def _slug(text: str) -> str:
    return "-".join(re.findall(r"[a-z0-9]+", text.lower())[:6]) or "file"


def compose_request(request: str) -> Job | None:
    text = request.strip().rstrip(".!")
    pictures = not _NO_PICTURES.search(text)
    sources = bool(_WITH_SOURCES.search(text))
    text = _WITH_SOURCES.sub("", _PICTURE_WORDS.sub("", text))
    if found := _DECK.fullmatch(text):
        # A number the user gives counts every slide: cover, agenda, closing and picture credits come out of it.
        extra = 4 if pictures else 3
        count = min(max(int(found["count"]) - extra, 2), 15) if found["count"] else DEFAULT_SLIDES
        return Job("presentation", found["topic"], (found["style"] or found["style2"] or "midnight").lower(), count,
                   found["path"] or "", pictures, sources)
    if found := _REPORT.fullmatch(text):
        return Job("document", found["topic"], (found["style"] or found["style2"] or "clean").lower(), 5,
                   found["path"] or "", False, sources)
    if found := _SHEET.fullmatch(text):
        return Job("spreadsheet", found["pairs"], "", 0, found["path"] or "")
    return None


def sheet_rows(pairs: str) -> list:
    rows = [["Item", "Amount"]]
    for label, number in re.findall(r"(?:^|,|\band\b)\s*([^,]+?) (\d+(?:\.\d+)?)(?=\s*(?:,|\band\b|$))", pairs):
        rows.append([label.strip().capitalize(), float(number) if "." in number else int(number)])
    return rows


def extract_json(text: str) -> str | None:
    """The first complete JSON object in a model's reply, or None."""
    start = text.find("{")
    while start >= 0:
        try:
            value, _ = json.JSONDecoder().raw_decode(text[start:])
            return json.dumps(value)
        except ValueError:
            start = text.find("{", start + 1)
    return None


def _free_path(agent, folder: str, name: str, suffix: str) -> str:
    listed = agent.execute(Call("compose", "list_files", {"path": "."}))
    taken = json.dumps(listed).casefold()
    candidate, number = f"{folder}/{name}{suffix}", 1
    while f"{name}{'' if number == 1 else f'-{number}'}{suffix}".casefold() in taken:
        number += 1
    return candidate if number == 1 else f"{folder}/{name}-{number}{suffix}"


def run_compose(agent, job: Job) -> str:
    if job.kind == "spreadsheet":
        path = job.path or _free_path(agent, "documents", _slug(job.topic), ".xlsx")
        call = Call("compose", "make_spreadsheet", {"path": path, "rows": json.dumps(sheet_rows(job.topic))})
    else:
        deck = job.kind == "presentation"
        found = []
        if job.sources:  # only what Wikipedia says goes in, each point numbered to its page
            researched = agent.execute(Call("compose", "research", {"topic": job.topic, "limit": 5}))
            found = researched.get("sources", []) if isinstance(researched, dict) else []
            if not found:
                return "Task incomplete. I found no sources for that topic, so I made nothing uncited."
            prompt = outline_prompt(job.topic, found, job.kind, job.count)
        else:
            prompt = PROMPT.format(kind=job.kind, topic=job.topic, count=job.count,
                                   shape=DECK_SHAPE if deck else REPORT_SHAPE)
        outline = None
        for _ in range(2):  # a small model sometimes adds words around the JSON or cuts it short
            outline = extract_json(agent._complete([{"role": "user", "content": prompt}], []).text)
            if outline:
                break
        if not outline:
            return "Task incomplete. The model did not return a usable outline; try again or use a larger model."
        if found:
            outline = json.dumps({**json.loads(outline), "sources": found}, ensure_ascii=False)
        suffix = ".pptx" if deck else ".docx"
        path = job.path or _free_path(agent, "presentations" if deck else "documents", _slug(job.topic), suffix)
        call = Call("compose", f"make_{job.kind}", {"path": path, "outline": outline, "style": job.style,
                                                  **({"pictures": job.pictures} if deck else {})})
    result = agent.execute(call)
    if "error" in result:
        return "Task incomplete. " + result["error"]
    if not result.get("verified"):
        return "Task incomplete. The saved file could not be verified."
    return result["say"]
