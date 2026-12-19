"""Cited background on a topic from Wikipedia, which needs no account or key.

Only the topic words leave this computer. Every source is a Wikipedia page, with the licence it is shared under and
the date of the revision that was read, so a statement can be traced back.
"""
import re
import time
from urllib.parse import urlsplit

API_URL = "https://en.wikipedia.org/w/api.php"
HOST_SUFFIX = ".wikipedia.org"
AGENT = {"User-Agent": "DesktopAssistant/0.3 (topic research; local program)"}
LICENCE = "CC BY-SA 4.0"
TIMEOUT_SECONDS = 20
MAX_LIMIT, MAX_TOPIC, MAX_EXTRACT = 8, 120, 900
MAX_RETRY_WAIT_SECONDS = 20
VAGUE = re.compile(r"may (?:also )?refer to|can refer to|disambiguation", re.I)


def _clean_topic(topic: str) -> str:
    topic = re.sub(r"\s+", " ", topic).strip(" '\"?.!")
    if not topic or len(topic) > MAX_TOPIC:
        raise ValueError("Say a topic of a few words")
    return topic


def _trim(text: str) -> str:
    """The extract cut at the end of a sentence, so a quoted fact is never half a sentence."""
    text = re.sub(r"\s+", " ", text).strip()
    if len(text) <= MAX_EXTRACT:
        return text
    cut = text[:MAX_EXTRACT]
    stop = max(cut.rfind(". "), cut.rfind("! "), cut.rfind("? "))
    return cut[:stop + 1] if stop > MAX_EXTRACT // 2 else cut.rstrip() + "..."


def sources_from(pages: list[dict]) -> list[dict]:
    """Usable sources from an API reply: real articles with text, on Wikipedia over https, best match first."""
    found = []
    for page in pages:
        extract, url = page.get("extract") or "", page.get("fullurl") or ""
        parts = urlsplit(url)
        if (not extract.strip() or VAGUE.search(extract[:300]) or parts.scheme != "https"
                or not (parts.hostname or "").endswith(HOST_SUFFIX)):
            continue
        revised = ((page.get("revisions") or [{}])[0].get("timestamp") or "")[:10]
        found.append((page.get("index", 0), {
            "title": page.get("title", ""), "extract": _trim(extract), "url": url, "licence": LICENCE,
            "revised": revised}))
    return [entry for _, entry in sorted(found, key=lambda item: item[0])]


def _get(params: dict) -> dict:
    import requests
    reply = requests.get(API_URL, headers=AGENT, params=params, timeout=TIMEOUT_SECONDS)
    if reply.status_code == 429:  # asked to slow down: wait as long as it says, once
        wait = reply.headers.get("Retry-After", "")
        time.sleep(min(int(wait) if wait.isdigit() else 5, MAX_RETRY_WAIT_SECONDS))
        reply = requests.get(API_URL, headers=AGENT, params=params, timeout=TIMEOUT_SECONDS)
    reply.raise_for_status()
    return reply.json()


def research(topic: str, limit: int = 4):
    """The first paragraphs of the best-matching Wikipedia pages, each with its link, licence and revision date."""
    topic, limit = _clean_topic(topic), min(max(limit, 1), MAX_LIMIT)
    import requests
    try:
        data = _get({
            "action": "query", "format": "json", "formatversion": "2", "generator": "search",
            "gsrsearch": topic, "gsrnamespace": "0", "gsrlimit": str(limit + 2), "prop": "extracts|info|revisions",
            "exintro": "1", "explaintext": "1", "exlimit": "max", "inprop": "url", "rvprop": "timestamp"})
    except (requests.RequestException, ValueError) as exc:
        raise RuntimeError(f"Wikipedia did not answer: {exc}"[:300]) from exc
    sources = sources_from(data.get("query", {}).get("pages", []))[:limit]
    if not sources:
        return {"sources": [], "say": f"I found nothing on Wikipedia about '{topic}'.", "verified": True}
    lines = [f"{number}. {s['title']}: {s['extract'][:200]}" for number, s in enumerate(sources, 1)]
    links = [f"[{number}] {s['title']} - {s['url']} ({s['licence']}, revised {s['revised'] or 'date unknown'})"
             for number, s in enumerate(sources, 1)]
    return {"sources": sources, "verified": True,
            "say": f"From Wikipedia about {topic}:\n" + "\n".join(lines) + "\n\nSources:\n" + "\n".join(links)}
