"""Rules for browsing and watching video: more websites and site searches, browser keys and player keys."""
import re
from urllib.parse import quote_plus

from ..models.types import Call

MAX_QUERY = 200
# Websites with no installed app of the same name, opened by saying "open <name>".
WEB_SITES = {
    "google mail": "mail.google.com", "youtube music": "music.youtube.com", "facebook": "facebook.com",
    "instagram": "instagram.com", "tiktok": "tiktok.com", "pinterest": "pinterest.com", "twitch": "twitch.tv",
    "prime video": "primevideo.com", "disney plus": "disneyplus.com", "google flights": "google.com/travel/flights",
    "google earth": "earth.google.com", "canva": "canva.com", "figma": "figma.com",
}
# Names that may also be installed apps: the website is opened only when the request says so.
APP_SITES = {
    "outlook": "outlook.live.com", "spotify": "open.spotify.com", "office": "office.com",
    "teams": "teams.microsoft.com", "onedrive": "onedrive.live.com", "discord": "discord.com/app",
    "slack": "app.slack.com", "zoom": "zoom.us", "telegram": "web.telegram.org", "notion": "notion.so",
}
# Sites whose own search page is not in the main search table.
SEARCHES = {
    "gmail": "https://mail.google.com/mail/u/0/#search/{q}",
    "google drive": "https://drive.google.com/drive/search?q={q}",
    "youtube music": "https://music.youtube.com/search?q={q}",
    "spotify": "https://open.spotify.com/search/{q}",
    "linkedin": "https://www.linkedin.com/search/results/all/?keywords={q}",
    "twitter": "https://x.com/search?q={q}",
    "twitch": "https://www.twitch.tv/search?term={q}",
    "netflix": "https://www.netflix.com/search?q={q}",
}
_VIDEO = r"(?: (?:the |this )?video)"
# Pattern, key. Player keys are single letters, so every phrase names the video: a bare word must never type.
KEY_RULES = (
    (rf"full ?screen{_VIDEO}|(?:make )?(?:the |this )?video full ?screen|exit video full ?screen", "f"),
    (r"(?:theat(?:er|re)) mode", "t"),
    (r"(?:(?:turn (?:on|off)|show|hide|toggle) )?(?:the )?(?:captions|subtitles)(?: (?:on|off))?", "c"),
    (rf"(?:un)?mute{_VIDEO}", "m"),
    (rf"(?:pause|resume|play) (?:the |this )?youtube{_VIDEO}?", "k"),
    (rf"(?:skip|jump|go) (?:forward|ahead)(?: (?:10|ten) seconds)?(?: in{_VIDEO})?", "l"),
    (rf"(?:skip|jump|go) back(?:ward)?s? (?:10|ten) seconds(?: in{_VIDEO})?|rewind{_VIDEO}", "j"),
    (rf"speed up{_VIDEO}|play (?:it |the video )?faster", "shift+."),
    (rf"slow down{_VIDEO}|play (?:it |the video )?slower", "shift+,"),
    (r"(?:play )?(?:the )?next video on youtube", "shift+n"),
    (r"(?:(?:open|enter|turn on|exit) )?(?:the )?(?:reading|reader) (?:mode|view)|immersive reader", "f9"),
    (r"(?:open )?(?:the )?(?:developer|dev) tools", "f12"),
    (r"(?:go to )?(?:the )?(?:browser )?home ?page", "alt+home"),
    (r"stop loading(?: (?:the )?page)?", "escape"),
    (r"(?:open )?(?:the )?bookmarks? manager|(?:show|open) (?:all )?(?:my )?bookmarks", "ctrl+shift+o"),
    (r"(?:show|hide|toggle) (?:the )?bookmarks? bar", "ctrl+shift+b"),
    (r"search (?:my |the )?(?:open )?tabs", "ctrl+shift+a"),
    (r"close (?:the |this )?browser window|close all (?:the )?tabs", "ctrl+shift+w"),
    # Only opens the browser's own dialog; nothing is deleted until the person confirms it there.
    (r"(?:open )?clear (?:my )?(?:browsing data|browser history|browser cache)", "ctrl+shift+delete"),
)
_KEYS = tuple((re.compile(pattern, re.I), key) for pattern, key in KEY_RULES)
_APP_NAMES = "|".join(map(re.escape, APP_SITES))
_WEB_NAMES = "|".join(map(re.escape, sorted(WEB_SITES, key=len, reverse=True)))
_SEARCH_NAMES = "|".join(map(re.escape, sorted(SEARCHES, key=len, reverse=True)))
_OPEN = r"(?:open|go to|launch|show me)(?: the)?"
_SITE = re.compile(rf"{_OPEN} (?:({_WEB_NAMES})(?: website| site)?|"
                   rf"({_APP_NAMES}) (?:website|site|online|web|(?:in|on) (?:the |my )?(?:browser|web))|"
                   rf"(?:web|online) ({_APP_NAMES}))", re.I)
_SEARCH = (
    (re.compile(rf"(?:search|look up|find|look for) (.+?) (?:on|in) ({_SEARCH_NAMES})", re.I), 2, 1),
    (re.compile(rf"(?:search|look up|find|look for) ({_SEARCH_NAMES}) for (.+)", re.I), 1, 2),
)


def _open(url: str) -> Call:
    return Call("direct", "open_url", {"url": url})


_GOOGLE_IMAGES = re.compile(
    r"(?:(?:show|find|search) (?:me )?)?google (?:images|pictures|photos) (?:of|for) (.{2,100})|"
    r"(?:search|find) (?:for )?(?:images|pictures|photos) of (.{2,100}?) on google", re.I)


def match_browser(text: str, handle: int | None) -> Call | None:
    """A website or search to open, or, when a window is known, a key to press in it."""
    text = text.strip().rstrip(".?!")
    if found := _GOOGLE_IMAGES.fullmatch(text):
        # tbs=il:cl asks Google for pictures whose licence allows reuse.
        query = quote_plus((found[1] or found[2]).strip(" '\""))
        return _open(f"https://www.google.com/search?tbm=isch&tbs=il:cl&q={query}")
    if found := _SITE.fullmatch(text):
        web, app = found[1], found[2] or found[3]
        return _open("https://" + (WEB_SITES[web.lower()] if web else APP_SITES[app.lower()]))
    for pattern, site, words in _SEARCH:
        if found := pattern.fullmatch(text):
            query = found[words].strip(" '\"")
            if query and len(query) <= MAX_QUERY and "\n" not in query:
                return _open(SEARCHES[found[site].lower()].replace("{q}", quote_plus(query)))
    if handle is None:
        return None
    for pattern, key in _KEYS:
        if pattern.fullmatch(text):
            return Call("direct", "press_key", {"handle": handle, "key": key})
    return None
