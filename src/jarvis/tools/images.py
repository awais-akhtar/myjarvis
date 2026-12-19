"""Freely licensed pictures from Wikimedia Commons, with the credit each one asks for.

Only the search words leave this computer. A picture is accepted only from Wikimedia's own file server, as a real
JPEG or PNG under a size limit, and only under a licence that allows reuse.
"""
import io
import re
import time
from pathlib import Path
from typing import NamedTuple
from urllib.parse import urlsplit

SEARCH_URL = "https://commons.wikimedia.org/w/api.php"
FILE_HOSTS = {"upload.wikimedia.org", "thumb.wikimedia.org"}  # originals and thumbnails
AGENT = {"User-Agent": "DesktopAssistant/0.3 (presentation images)"}
TIMEOUT_SECONDS = 20
MAX_BYTES = 8_000_000
# Wikimedia serves its standard thumbnail sizes freely but limits full-size files, so originals must be wider.
MIN_WIDTH, WANTED_WIDTH = 1000, 960
PAUSE_SECONDS, MAX_RETRY_WAIT_SECONDS = 1.5, 20
FREE = re.compile(r"cc0|public domain|cc[ -]by(?:[ -]sa)?(?![ -]n[cd])", re.I)
SKIPPED = re.compile(r"logo|icon|flag|map|diagram|chart|coat of arms|seal of|signature|screenshot", re.I)
FILLER = {"the", "and", "for", "why", "how", "your", "our", "with", "about", "what", "next", "steps", "more"}


class Picture(NamedTuple):
    path: Path
    width: int
    height: int
    credit: str


def keywords(text: str) -> list[str]:
    return [w for w in re.findall(r"[a-z]{3,}", text.lower()) if w not in FILLER]


def _plain(value: str) -> str:
    return re.sub(r"<[^>]+>", "", value or "").strip()


def candidates(pages: list[dict], words: list[str]) -> list[dict]:
    """Usable search results, those naming more of the search words first."""
    ranked = []
    for page in pages:
        info = (page.get("imageinfo") or [{}])[0]
        meta = {k: _plain(str(v.get("value", ""))) for k, v in (info.get("extmetadata") or {}).items()}
        title = page.get("title", "").removeprefix("File:")
        licence = meta.get("LicenseShortName", "")
        url = info.get("thumburl", "")
        if (info.get("mime") not in {"image/jpeg", "image/png"} or info.get("width", 0) < MIN_WIDTH
                or info.get("width", 0) < 0.7 * info.get("height", 1) or not FREE.search(licence)
                or SKIPPED.search(title) or urlsplit(url).scheme != "https"
                or urlsplit(url).hostname not in FILE_HOSTS):
            continue
        said = f"{title} {meta.get('ImageDescription', '')}".lower()
        score = sum(word in said for word in words)
        if score:
            author = meta.get("Artist", "")[:60] or "unknown author"
            credit = f"{title.rsplit('.', 1)[0][:70]} by {author}, {licence}, via Wikimedia Commons"
            if info.get("descriptionurl"):
                credit += f". {info['descriptionurl']}"
            ranked.append((-score, page.get("index", 0), {"url": url, "credit": credit}))
    return [entry for _, _, entry in sorted(ranked, key=lambda item: item[:2])]


def _search(query: str) -> list[dict]:
    import requests
    reply = requests.get(SEARCH_URL, headers=AGENT, timeout=TIMEOUT_SECONDS, params={
        "action": "query", "format": "json", "formatversion": "2", "generator": "search", "gsrnamespace": "6",
        "gsrsearch": f"{query} filetype:bitmap", "gsrlimit": "20", "prop": "imageinfo",
        "iiprop": "url|size|mime|extmetadata", "iiurlwidth": str(WANTED_WIDTH)})
    reply.raise_for_status()
    return reply.json().get("query", {}).get("pages", [])


def _download(url: str, target: Path) -> tuple[int, int]:
    import requests
    from PIL import Image
    time.sleep(PAUSE_SECONDS)
    reply = requests.get(url, headers=AGENT, timeout=TIMEOUT_SECONDS, stream=True, allow_redirects=False)
    if reply.status_code == 429:  # asked to slow down: wait as long as it says, once
        wait = reply.headers.get("Retry-After", "")
        time.sleep(min(int(wait) if wait.isdigit() else 10, MAX_RETRY_WAIT_SECONDS))
        reply = requests.get(url, headers=AGENT, timeout=TIMEOUT_SECONDS, stream=True, allow_redirects=False)
    with reply:
        reply.raise_for_status()
        data = b""
        for block in reply.iter_content(65536):
            data += block
            if len(data) > MAX_BYTES:
                raise ValueError("The picture is too large")
    with Image.open(io.BytesIO(data)) as image:
        if image.format not in {"JPEG", "PNG"}:
            raise ValueError("Not a JPEG or PNG picture")
        size = image.size
        image.verify()
    target.write_bytes(data)
    return size


def find_picture(query: str, folder: Path, used: set) -> Picture | None:
    """A picture for the words that has not been used yet, or None; a missing picture never stops the work."""
    words = keywords(query)
    if not words:
        return None
    import requests
    # The full wording first, then fewer words, because Commons matches all of them.
    for count in dict.fromkeys((len(words), 2, 1)):
        try:
            found = candidates(_search(" ".join(words[:count])), words)
        except (requests.RequestException, ValueError):
            return None
        for entry in found:
            if entry["url"] in used:
                continue
            used.add(entry["url"])
            target = folder / f"picture-{len(used)}.img"
            try:
                width, height = _download(entry["url"], target)
            except (requests.RequestException, ValueError, OSError):
                continue
            return Picture(target, width, height, entry["credit"])
    return None
