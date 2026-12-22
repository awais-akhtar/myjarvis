"""Deterministic routing for common commands on small local models."""
import json
import re
from datetime import datetime
from urllib.parse import quote_plus, urlencode

from ..models.types import Call
from ..tools.actions import POWERSHELL
from ..tools.desktop import SETTINGS_PAGES
from ..tools.focus import match_window
from ..tools.keys import APP_SHORTCUTS, KEY_SEQUENCES
from .browser_commands import match_browser
from .device_commands import match_device
from .document_commands import match_document
from .everyday_commands import match_everyday
from .extra_commands import match_extras, match_extras_late
from .form_commands import match_forms
from .navigation_commands import match_navigation
from .office_commands import match_office
from .plain_speech import natural_command
from .research_commands import match_research
from .skill_commands import match_skills
from .spoken_numbers import as_digits
from .undo_commands import match_undo
from .wake import NAME
from .watch_commands import match_watch
from .window_commands import match_window as match_window_state

QUOTED = r"""(['"])(.*?)\1"""
# An application name is a short phrase; commas and quotes mean the sentence holds more than one instruction.
APP_NAME = r"[^,'\x22]+"
# Everyday phrases for keys that press_key already supports.
# Matching ignores FILLER words and one leading LEAD verb, so "open a new tab" needs no entry of its own.
SPOKEN_KEYS = {
    "scroll down": "pagedown", "scroll+up": "pageup", "page down": "pagedown", "page+up": "pageup",
    "select all": "ctrl+a", "select everything": "ctrl+a", "copy": "ctrl+c", "cut": "ctrl+x", "paste": "ctrl+v",
    "undo": "ctrl+z", "redo": "ctrl+y", "save": "ctrl+s", "find": "ctrl+f", "new tab": "ctrl+t",
    "close tab": "ctrl+w", "refresh": "f5", "reload": "f5", "refresh page": "f5", "reload page": "f5",
    "go back": "alt+left", "go forward": "alt+right", "zoom in": "ctrl+plus", "zoom out": "ctrl+minus",
    "bigger": "ctrl+plus", "smaller": "ctrl+minus", "new document": "ctrl+n", "new window": "ctrl+n",
    "snap left": "win+left", "snap window left": "win+left", "snap right": "win+right",
    "snap window right": "win+right", "show desktop": "win+d", "switch window": "alt+tab",
    "next window": "alt+tab", "switch windows": "alt+tab", "switch tab": "ctrl+tab", "switch tabs": "ctrl+tab",
    "switch to next tab": "ctrl+tab", "go to next tab": "ctrl+tab", "switch to previous tab": "ctrl+shift+tab",
    "go to previous tab": "ctrl+shift+tab",
    "bold": "ctrl+b", "italic": "ctrl+i", "underline": "ctrl+u", "print": "ctrl+p", "open file": "ctrl+o",
    "reopen closed tab": "ctrl+shift+t", "reopen tab": "ctrl+shift+t", "next tab": "ctrl+tab",
    "previous tab": "ctrl+shift+tab", "address bar": "ctrl+l", "go to address bar": "ctrl+l",
    "bookmark": "ctrl+d", "bookmark page": "ctrl+d", "full screen": "f11", "fullscreen": "f11",
    "exit full screen": "f11", "rename": "f2", "find next": "f3", "go to top": "ctrl+home",
    "top of page": "ctrl+home", "go to bottom": "ctrl+end", "bottom of page": "ctrl+end",
    "delete word": "ctrl+backspace", "reset zoom": "ctrl+0", "hard refresh": "ctrl+f5",
    "incognito": "ctrl+shift+n", "private window": "ctrl+shift+n", "save as": "ctrl+shift+s",
    "task manager": "ctrl+shift+esc", "file explorer shortcut": "win+e", "run dialog": "win+r",
    "quick settings": "win+a", "notification center": "win+n", "clipboard history": "win+v",
    "emoji picker": "win+period", "emojis": "win+period", "task view": "win+tab",
    "minimize all windows": "win+m", "minimize all": "win+m", "screen snip": "win+shift+s",
    "snipping tool": "win+shift+s", "search windows": "win+s", "windows search": "win+s",
    "windows settings": "win+i", "select line": "home",
    # Reading and moving about a document
    "scroll to top": "ctrl+home", "scroll to bottom": "ctrl+end", "end of line": "end", "go to end of line": "end",
    "start of line": "home", "beginning of line": "home", "go to start of line": "home",
    "go to beginning of line": "home", "go to line": "ctrl+g", "go to cell": "ctrl+g",
    "select to end": "ctrl+shift+end", "select to start": "ctrl+shift+home",
    # Windows and menus
    "help": "f1", "context menu": "shift+f10", "properties": "alt+enter", "new folder": "ctrl+shift+n",
    "next monitor": "win+shift+right", "previous monitor": "win+shift+left", "cancel": "escape", "dismiss": "escape",
    # Word and text editors
    "spell check": "f7", "insert link": "ctrl+k", "align left": "ctrl+l", "align center": "ctrl+e",
    "align right": "ctrl+r", "justify": "ctrl+j", "bigger font": "ctrl+]", "smaller font": "ctrl+[",
    "find and replace": "ctrl+h", "replace": "ctrl+h", "print preview": "ctrl+p", "zoom to 100 percent": "ctrl+0",
    # Excel
    "select column": "ctrl+space", "select row": "shift+space", "next sheet": "ctrl+pagedown",
    "previous sheet": "ctrl+pageup", "format cells": "ctrl+1", "fill down": "ctrl+d", "fill right": "ctrl+r",
    "autosum": "alt+equals",
    # Browsers and players
    "show history": "ctrl+h", "browser history": "ctrl+h", "browser downloads": "ctrl+j", "fast forward": "right",
    "rewind": "left",
    # PowerPoint
    "start slideshow": "f5", "slideshow from": "shift+f5", "new slide": "ctrl+m"}
# Websites that can be opened by name. A name that is also an installed app is left out on purpose.
FILE_TYPES = "docx|xlsx|pptx|txt|md|pdf|png|csv|html|json|ya?ml|ini"
# Sites that have a search page: spoken name -> address with {q} where the search words go.
SEARCH_SITES = {
    "youtube": "https://www.youtube.com/results?search_query={q}", "amazon": "https://www.amazon.com/s?k={q}",
    "wikipedia": "https://en.wikipedia.org/w/index.php?search={q}", "github": "https://github.com/search?q={q}",
    "google maps": "https://www.google.com/maps/search/{q}", "maps": "https://www.google.com/maps/search/{q}",
    "reddit": "https://www.reddit.com/search/?q={q}", "stack overflow": "https://stackoverflow.com/search?q={q}",
    "google images": "https://www.google.com/search?tbm=isch&q={q}", "images": "https://www.google.com/search?tbm=isch&q={q}",
    "google news": "https://news.google.com/search?q={q}", "news": "https://news.google.com/search?q={q}",
    "google scholar": "https://scholar.google.com/scholar?q={q}", "imdb": "https://www.imdb.com/find/?q={q}",
    "ebay": "https://www.ebay.com/sch/i.html?_nkw={q}", "bing": "https://www.bing.com/search?q={q}",
    "duckduckgo": "https://duckduckgo.com/?q={q}", "google": "https://www.google.com/search?q={q}",
}
LANGUAGES = {"french": "fr", "spanish": "es", "german": "de", "arabic": "ar", "urdu": "ur", "hindi": "hi",
             "chinese": "zh-CN", "japanese": "ja", "korean": "ko", "italian": "it", "portuguese": "pt",
             "russian": "ru", "turkish": "tr", "dutch": "nl", "english": "en"}
MAX_QUERY = 200
SITES = {"youtube": "youtube.com", "gmail": "mail.google.com", "github": "github.com", "chatgpt": "chatgpt.com",
         "linkedin": "linkedin.com", "wikipedia": "wikipedia.org", "whatsapp web": "web.whatsapp.com",
         "google translate": "translate.google.com", "google drive": "drive.google.com", "amazon": "amazon.com",
         "google maps": "maps.google.com", "maps": "maps.google.com", "reddit": "reddit.com", "twitter": "x.com",
         "stack overflow": "stackoverflow.com", "google docs": "docs.google.com",
         "google sheets": "sheets.google.com", "google calendar": "calendar.google.com",
         "google photos": "photos.google.com", "google keep": "keep.google.com", "google meet": "meet.google.com",
         "claude": "claude.ai", "news": "news.google.com", "weather": "weather.com", "netflix": "netflix.com",
         "google": "google.com", "bing": "bing.com", "duckduckgo": "duckduckgo.com"}
# Key words of spoken questions about this computer, mapped to the fixed topics that system_info can read. A short
# sentence with one of them is a question; a request to change something ("turn off wifi") is not.
INFO_TOPICS = {
    "battery": r"battery", "disk": r"(?:disk|drive|storage|free) space|how full", "ip": r"\bip\b",
    "name": r"computer(?:'s)? name|computer called|pc name",
    "apps": r"(?:running|open) (?:apps|programs)|(?:apps|programs) are (?:running|open)|what(?:'s| is) running",
    "uptime": r"uptime|been (?:on|running) for|how long has", "wifi": r"wi-?fi",
    "processor": r"what (?:processor|cpu)|which (?:processor|cpu)|processor name|cpu model",
    "cpu": r"\bcpu\b|processor (?:usage|load)|how busy",
    "memory": r"\bram\b|\bmemory\b", "os": r"windows version|which windows|what windows|operating system|\bos\b",
    "user": r"user ?name|who am i|who is logged", "timezone": r"time ?zone",
    "resolution": r"screen (?:resolution|size)|resolution", "gpu": r"\bgpu\b|graphics card|video card",
    "internet": r"\bonline\b|internet (?:working|connection|access)|connected to the internet",
    "printers": r"printers?", "downloads": r"downloads (?:folder )?size|how big is (?:my )?downloads",
}
INFO_MAX_WORDS = 10
INFO_CHANGES = re.compile(
    r"\b(?:turn|switch|set|change|connect|disconnect|enable|disable|settings|forget|reset)\b", re.I)
FILLER = {"a", "an", "the", "this", "that", "my", "another", "one", "up", "it", "here", "please", "just", "now",
          "again", "bit", "little", "for", "me"}
LEAD = {"open", "create", "start", "make", "give", "show", "bring", "do", "let", "take"}
KEYS = "|".join(re.escape(name) for name in sorted(KEY_SEQUENCES, key=len, reverse=True))
# Spoken volume phrases, and the media key that each one presses.
VOLUME_PHRASES = {r"(?:turn (?:the )?volume up|volume up|louder|turn it up)": "volumeup",
                  r"(?:turn (?:the )?volume down|volume down|quieter|turn it down)": "volumedown"}
VOLUME_PHRASES.update({
    r"(?:(?:increase|raise) (?:the )?(?:volume|sound)|turn up the (?:volume|sound))": "volumeup",
    r"(?:(?:decrease|lower|reduce) (?:the )?(?:volume|sound)|turn down the (?:volume|sound))": "volumedown"})
_BRIGHTNESS_STEP = re.compile(r"(increase|raise|turn up|decrease|lower|reduce|turn down|dim) "
                              r"(?:the )?(?:screen )?(?:brightness|screen brightness)", re.I)
# How a thing works or what a word means is conversation, not a question about this computer.
_NOT_ABOUT_THIS_PC = re.compile(
    r"^(?:explain\b|why\b|how (?:do|can|should|would) (?:i|you|we)\b(?! check| see| find)|how to\b|"
    r"what(?:'s| is| are) (?:a |an )?(?:memory|ram|cpu|gpu|operating system|wi-?fi|printer|uptime)$)|"
    r"\b(?:work|works)$", re.I)
_ADDRESS = re.compile(
    r"^(?:(?:hey|ok|okay)[, ]+)?(?:" + NAME + r"\b[,!. ]*)?"
    r"(?:(?:can|could|would|will) you\s+(?!explain))?(?:(?:please|kindly)[, ]+)?"
    r"(?:(?:i(?:'d| would)? ?(?:want|need|wish|like)(?: you)?(?: to)?|let's|go ahead and|you (?:can|should|may))\s+)?"
    r"(?:(?:please|kindly)[, ]+)?", re.I)


OPENED_BY_KEY = {"ctrl+t", "ctrl+n", "ctrl+shift+t", "ctrl+shift+n", "ctrl+o", "win+r", "win+v", "win+period"}


def key_phrase(text: str) -> str | None:
    """The key a spoken phrase asks for, ignoring filler words and one leading verb such as "open"."""
    text = re.sub(r"\b(page|scroll|go|move) up\b", r"\1+up", text.lower())  # "up" alone is a filler word
    words = [word for word in re.findall(r"[a-z0-9+']+", text) if word not in FILLER]
    for start in (0, 1):
        if start <= len(words) - 1 and (start == 0 or words[0] in LEAD):
            key = SPOKEN_KEYS.get(" ".join(words[start:]))
            if key:
                return key
    return None


def _file_command(text: str) -> Call | None:
    """Route spoken file and PDF tasks. File names must be explicit, so ordinary sentences do not match."""
    name = r"""['"]?([\w./\\ -]+?\.\w{2,5})['"]?"""
    said = r"""(?:saying|with(?: the)? text|containing) (['"]?)(.+?)\2"""
    patterns = [
        (r"(?:create|make)(?: a)? folder(?: called| named)? ([\w./\\ -]+)", "file_task",
         lambda m: {"action": "folder", "path": m[1]}),
        (rf"(?:create|make|write)(?: a)? (?:note|file)(?: called| named)? {name} {said}", "file_task",
         lambda m: {"action": "create", "path": m[1], "target": m[3].replace("\\n", "\n")}),
        (rf"(copy|move|rename) {name} (?:to|into|as) ([\w./\\ -]+)", "file_task",
         lambda m: {"action": "copy" if m[1].lower() == "copy" else "move", "path": m[2], "target": m[3]}),
        (rf"open (?:the )?(?:file )?{name}", "file_task", lambda m: {"action": "open", "path": m[1]}),
        (rf"(?:create|make)(?: a)? pdf(?: called| named)? {name} {said}", "make_pdf",
         lambda m: {"path": m[1], "text": m[3]}),
        (rf"(?:convert|turn) {name} (?:in)?to (?:a )?pdf", "make_pdf",
         lambda m: {"path": m[1].rsplit(".", 1)[0] + ".pdf", "source": m[1]}),
        (r"""save (https?://\S+) (?:as|to) ['"]?([\w./\\ -]+\.pdf)['"]?""", "make_pdf",
         lambda m: {"url": m[1], "path": m[2]}),
    ]
    for pattern, tool, arguments in patterns:
        match = re.fullmatch(pattern, text, re.I)
        if match:
            return Call("direct", tool, arguments(match))
    return None


_ON_A_SITE = re.compile(r" on (?:the )?[\w.]+$", re.I)
_NAMED_BROWSER = re.compile(r"^(open|launch|start) (?:my |the )?(chrome|edge|firefox|brave)(?: browser)?\b", re.I)


def strip_address(text: str) -> str:
    """Remove the wake word and polite framing, so spoken requests match the same commands as typed ones."""
    text = text.strip()
    bare = _ADDRESS.sub("", text, count=1)
    if bare != text:
        bare = re.sub(r",?\s+please[.?!]*$|[?!]+$", "", bare, flags=re.I)
    # "open my Chrome browser" means the app called Chrome.
    return natural_command(as_digits(_NAMED_BROWSER.sub(r"\1 \2", bare or text)), APP_SHORTCUTS)


def window_title_request(text):
    """Extract an explicitly named window for unique title resolution."""
    match = re.fullmatch(r"(focus(?: window)?|switch to|close window) (.+?)\.?", text.strip(), re.I)
    if not match or match[2].isdigit() or key_phrase(text):  # "switch to the next tab" is a key press
        return None
    title = match[2].strip().strip("'\x22")
    return (("close" if match[1].lower() == "close window" else "focus"), title) if title else None


APP_VERBS = (r"click|press|select|toggle|expand|collapse|type|set|save|scroll|copy|paste|cut|undo|redo|find|draw|"
             r"minimize|maximize|restore|snap|close|inspect|read")
PRONOUNS = {"my", "this", "that", "these", "those", "the", "a", "an", "some", "your", "our"}
NOT_APPS = {"tab", "tabs", "window", "this", "that", "it", "here", "desktop", "page", "all", "everything", "document",
            "file", "folder", "notes", "text", "screen", "browser", "box", "field", "menu", "dialog", "list",
            "popup", "pop up", "pop-up", "dialog box", "message box", "privacy notice", "privacy screen",
            "welcome screen"}
_APP = r"([\w .+#-]{2,30}?)"


def app_target(text: str) -> tuple[str, str, bool] | None:
    """Split "click Save in Notepad" or "In Notepad, click Save" into (app, command, exact_title_needed).

    A bare "close notepad" has no word marking the name as an application, so it only counts when the window
    title matches the name exactly; the caller decides that with the third value.
    """
    text = text.strip().rstrip(".")
    lead = re.fullmatch(rf"in (?:the )?{_APP}(?: app| window)?, (.+)", text, re.I)
    if lead and not re.fullmatch(r"(?:test )?window (?:handle )?\d+", lead[1], re.I):
        return lead[1], lead[2], False
    tail = re.fullmatch(rf"(.+?) (?:in|on|inside|within|into) (?:the )?{_APP}(?: app| window)?", text, re.I)
    if tail and (re.match(rf"(?:{APP_VERBS})\b", tail[1], re.I) or key_phrase(tail[1])):
        return tail[2], tail[1], False
    bare = re.fullmatch(rf"(close|minimize|maximize|restore|inspect|read|look at|switch to|go to|focus|show|bring up) "
                        rf"(?:the )?{_APP}( app| window)?", text, re.I)
    if (bare and bare[2].lower() not in NOT_APPS and bare[2].split()[0].lower() not in PRONOUNS
            and not bare[2].lower().endswith((" mode", " tab"))):  # "switch to night mode" is a routine, not an app
        verb = {"read": "inspect", "look at": "inspect", "switch to": "focus", "go to": "focus", "show": "focus",
                "bring up": "focus"}.get(bare[1].lower(), bare[1].lower())
        return bare[2], f"{verb} it", not bare[3]
    moved = re.fullmatch(rf"(?:move|send|put) (?:the )?{_APP}( app| window)? (?:to|on|onto) (?:the |my )?"
                         r"(next|other|previous|left|right|main|first|second|third) (?:screen|monitor|display)",
                         text, re.I)
    if moved and moved[1].lower() not in NOT_APPS and moved[1].split()[0].lower() not in PRONOUNS:
        return moved[1], f"move it to the {moved[3].lower()} screen", not moved[2]
    side = re.fullmatch(rf"(?:snap|move|put) (?:the )?{_APP}( app| window)? (?:to the )?(left|right)", text, re.I)
    if side and side[1].lower() not in NOT_APPS and side[1].split()[0].lower() not in PRONOUNS:
        return side[1], f"snap it {side[3].lower()}", not side[2]
    ask = re.fullmatch(rf"what(?:'s| is) (?:in|on) (?:the )?{_APP}( app| window)?", text, re.I)
    if ask and ask[1].lower() not in NOT_APPS and ask[1].split()[0].lower() not in PRONOUNS:
        return ask[1], "inspect it", not ask[2]
    return None


def resolve_app(name: str, windows: list, exact: bool = False) -> int | None:
    """The one window an application name refers to, or None when there is none or it is ambiguous."""
    name = name.strip().strip("'\"").casefold()
    if len(name) < 2 or name in NOT_APPS:
        return None
    return match_window(name, windows, exact)


_POPUP = r"(?:the |this )?(?:pop[- ]?up|dialog(?: box)?|message box|privacy (?:notice|screen)|welcome screen)"
READ_POPUP = re.compile(rf"what(?:'s| is) (?:on |in )?{_POPUP}(?: say(?:ing)?)?|what does {_POPUP} say|"
                        rf"read {_POPUP}|is there a pop[- ]?up", re.I)
CLOSE_POPUP = re.compile(rf"(?:close|dismiss|cancel|skip|decline|get rid of) {_POPUP}|not now|no thanks", re.I)


def match_window_command(text: str, handle: int | None) -> Call | None:
    """Route explicit window and named-control instructions to the tool layer."""
    # "click number three", "the first video" and "scroll down a bit" are not names of controls in a window.
    spoken = match_skills(text.strip().rstrip("."))
    if spoken and (spoken.name == "steer_pick" or spoken.arguments.get("amount") in {"small", "big"}):
        return spoken  # plain "scroll down" keeps its older meaning for a named window
    if re.fullmatch(r"click (?:on )?number \d+", text.strip().rstrip("."), re.I):
        return match_command(text)
    if handle is not None:
        for pattern, tool in ((READ_POPUP, "read_popup"), (CLOSE_POPUP, "close_popup")):
            if pattern.fullmatch(text.strip().rstrip(".?")):
                return Call("direct", tool, {"handle": handle})
    if call := match_undo(text.strip().rstrip(".")) or match_everyday(text) or match_extras(text.strip().rstrip(".")):
        return call
    if handle is not None and (call := match_browser(text, handle)):
        return call
    text = text.strip().rstrip(".")
    text = re.sub(r"\.\s*Verify\b.*$", "", text, flags=re.I)
    text = re.sub(r",?\s+and verify the result(?:\. Use the available tools)?$", "", text, flags=re.I)
    match = re.fullmatch(r"(focus|switch to|close) window (\d+)", text, re.I)
    if match:
        return Call("direct", "window_action", {
            "handle": int(match[2]), "action": "close" if match[1].lower() == "close" else "focus"})
    if handle is None:
        return None
    typed = rf"type (?:the (?:sentence|text|phrase|word|line) )?{QUOTED}(?: (?:into|in|to) .+)?"
    match = re.fullmatch(typed, text, re.I)
    if match:
        return Call("direct", "input_action", {"handle": handle, "action": "type", "text": match[2]})
    match = re.fullmatch(rf"(?:press|hit) ({KEYS})", text, re.I)
    key = match[1].lower() if match else key_phrase(text)
    if key:
        return Call("direct", "press_key", {"handle": handle, "key": key})
    stamp = re.fullmatch(r"(?:type|insert|write|put) (?:in )?(?:today's|the current|the|todays) (date|time)"
                         r"(?: and time)?(?: here)?", text, re.I)
    if stamp:
        now = datetime.now()
        shown = f"{now:%A, %d %B %Y}" if stamp[1].lower() == "date" else f"{now:%H:%M}"
        return Call("direct", "input_action", {"handle": handle, "action": "type", "text": shown})
    if re.fullmatch(r"(?:inspect|read|look at|list the controls in)(?: it| this window| the window)?", text, re.I):
        return Call("direct", "inspect_window", {"handle": handle})
    shape = r"(?:a |an |the )?(?:line|square|rectangle|triangle|cross)"
    match = re.fullmatch(rf"draw ({shape}(?:(?:,| and|, and) {shape})*)", text, re.I)
    if match:
        return Call("direct", "input_action", {"handle": handle, "action": "draw", "text": match[1].lower()})
    match = re.fullmatch(r"""type ([^'"].*)""", text, re.I)
    if match:
        return Call("direct", "input_action", {"handle": handle, "action": "type", "text": match[1]})
    match = re.fullmatch(r"(minimize|maximize|restore)(?: (?:it|this|this window|the window))?|"
                         r"(close) (?:it|this|this window)", text, re.I)
    if match:
        return Call("direct", "window_action", {"handle": handle, "action": (match[1] or match[2]).lower()})
    if re.fullmatch(r"(?:focus|switch to|show|bring up|go to) (?:it|this window|the window)|bring (?:it|this window) "
                    r"(?:to the )?(?:front|forward|top)", text, re.I):
        return Call("direct", "window_action", {"handle": handle, "action": "focus"})
    if moved := re.fullmatch(r"(?:move|send|put) (?:it|this|this window|the window) (?:to|on|onto) (?:the |my )?"
                             r"(next|other|previous|left|right|main|first|second|third) (?:screen|monitor|display)",
                             text, re.I):
        return Call("direct", "move_window_to_screen", {"handle": handle, "screen": moved[1].lower()})
    if tab := re.fullmatch(r"(?:go|switch) to (?:the )?(?:tab (\d)|(last) tab)", text, re.I):
        return Call("direct", "press_key", {"handle": handle, "key": f"ctrl+{9 if tab[2] else tab[1]}"})
    match = re.fullmatch(r"save (?:it|this|the document|the file)? ?as (.+)", text, re.I)
    if match:
        return Call("direct", "save_document", {"handle": handle, "path": match[1].strip().strip("'\x22")})
    match = re.fullmatch(r"""set (.+?) to (['"])(.*?)\2""", text, re.I)
    if match:
        return Call("direct", "control_action", {
            "handle": handle, "name": match[1].strip("'\x22"), "action": "set_text", "text": match[3]})
    match = re.fullmatch(r"(click|invoke|select|toggle|expand|collapse) (.+)", text, re.I)
    if match:
        action = {"click": "invoke"}.get(match[1].lower(), match[1].lower())
        name = re.sub(r"^(?:on )?the (.+) (?:button|link|tab)$|^on ", r"\1", match[2].strip(), flags=re.I)
        return Call("direct", "control_action", {"handle": handle, "name": name.strip("'\x22"), "action": action})
    return None


def match_front_command(text: str, handle: int) -> Call | None:
    """Route a command that names no window, to be run in the window the user is looking at.

    Only unambiguous commands qualify. "click the button" or "select the report" still go to the model, which can
    inspect the window or ask which control is meant.
    """
    call = match_window_command(text, handle)
    if call and call.name == "control_action":
        name = call.arguments["name"]
        if call.arguments["action"] != "invoke" or re.match(r"(?:the|a|an|that|this|it)\b", name, re.I):
            return None
    return call


_PLACE = r"(center|middle|top left|top right|bottom left|bottom right|top|bottom|left|right|\d{1,5}\s*,\s*\d{1,5})"
_STEP = r"((?:left|right|up|down)(?: (?:by )?\d{1,4})?(?: pixels?)?)"


def _mouse_command(text: str) -> Call | None:
    """Pointer commands that name no control: where, a screen position, or a direction to step in."""
    if re.fullmatch(r"where(?:'s| is) (?:the |my )?(?:mouse|cursor|pointer)(?: now)?", text, re.I):
        return Call("direct", "mouse", {"action": "position"})
    click = re.fullmatch(rf"(left |right |double |middle )?click(?: (?:it|here|there|now|again))?"
                         rf"(?: (?:at|on) (?:the )?{_PLACE})?", text, re.I)
    if click:
        kind = (click[1] or "").strip().lower()
        return Call("direct", "mouse", {"action": {"": "click", "left": "click"}.get(kind, kind),
                                        "target": (click[2] or "").lower()})
    move = re.fullmatch(rf"move (?:the |my )?(?:mouse|cursor|pointer)(?: to (?:the )?{_PLACE}| {_STEP})", text, re.I)
    if move:
        return Call("direct", "mouse", {"action": "move", "target": (move[1] or move[2]).lower()})
    drag = re.fullmatch(rf"drag(?: the (?:mouse|cursor))? from {_PLACE} to {_PLACE}", text, re.I)
    if drag:
        return Call("direct", "mouse", {"action": "drag", "target": drag[1].lower(), "to": drag[2].lower()})
    return None


def _web_lookup(text: str) -> Call | None:
    """Searches on a named site, directions, translation, definitions and weather, opened in the user's browser."""
    sites = "|".join(re.escape(name) for name in sorted(SEARCH_SITES, key=len, reverse=True))
    languages = "|".join(LANGUAGES)
    lookups = (
        (rf"(?:search|look up|find|look for) (.+?) (?:on|in) ({sites})", lambda m: (SEARCH_SITES[m[2].lower()], m[1])),
        (rf"(?:search|look up|find|look for) ({sites}) for (.+)", lambda m: (SEARCH_SITES[m[1].lower()], m[2])),
        (r"play (.+?) on youtube", lambda m: (SEARCH_SITES["youtube"], m[1])),
        (r"(?:give me |get |show me )?directions to (.+)|(?:how do i get|navigate) to (.+)",
         lambda m: ("https://www.google.com/maps/dir/?api=1&destination={q}", m[1] or m[2])),
        (rf"translate (.+?) (?:in)?to ({languages})",
         lambda m: ("https://translate.google.com/?sl=auto&tl=" + LANGUAGES[m[2].lower()] + "&text={q}&op=translate",
                    m[1])),
        (r"(?:define|meaning of|what does (.+?) mean)(?: (.+))?",
         lambda m: ("https://www.merriam-webster.com/dictionary/{q}", m[1] or m[2] or "")),
        (r"(?:what(?:'s| is) )?(?:the )?weather (?:in|for) (.+)|what(?:'s| is) the weather like in (.+)",
         lambda m: ("https://www.google.com/search?q=weather+{q}", m[1] or m[2])),
    )
    for pattern, build in lookups:
        match = re.fullmatch(pattern, text, re.I)
        if match:
            template, query = build(match)
            query = query.strip(" '\"")
            if query and len(query) <= MAX_QUERY and "\n" not in query:
                return Call("direct", "open_url", {"url": template.replace("{q}", quote_plus(query))})
    return None


def _arrange_command(text: str) -> Call | None:
    """"put Notepad and Paint side by side", "split the screen between Chrome and Notepad": the two names are looked
    up when the command runs."""
    name = r"([\w .+#-]{2,30}?)"
    found = (re.fullmatch(rf"(?:put|place|show|arrange|snap|open) {name} (?:and|next to|beside) {name}"
                          r"(?: (?:side by side|next to each other))", text, re.I)
             or re.fullmatch(rf"(?:put|place) {name} (?:next to|beside) {name}", text, re.I)
             or re.fullmatch(rf"(?:split|share|divide) (?:the |my )?screen (?:between|with) {name} and {name}",
                             text, re.I)
             or re.fullmatch(rf"(?:tile|snap) {name} and {name}", text, re.I))
    return Call("direct", "arrange_apps", {"first": found[1], "second": found[2]}) if found else None


LIVE_VIEWS = {
    "float this window": "mirror", "mirror this window": "mirror", "keep this window in view": "mirror",
    "magnify my cursor": "lens", "magnify my mouse": "lens", "show lens": "lens",
    "freeze lens": "freeze", "resume lens": "resume", "unfreeze lens": "resume",
    "read lens color": "color", "read lens colour": "color",
    "close lens": "dismiss", "close mirror": "dismiss", "close floating preview": "dismiss",
}


def match_command(text: str) -> Call | None:
    text = text.strip().rstrip(".")
    command = re.sub(r"\b(?:visual studio code|vs ?code)\b", "vs code", text.casefold()).replace(" the ", " ")
    if mode := LIVE_VIEWS.get(command.rstrip("?!")):
        return Call("direct", "live_view", {"mode": mode})
    if command in APP_SHORTCUTS:
        return Call("direct", "app_shortcut", {"command": command})
    match = re.fullmatch(r"run powershell:? (.+)", text, re.I | re.S)
    if match:
        argv = [*POWERSHELL, match[1].strip()]
        return Call("direct", "run_command", {"argv": json.dumps(argv)})
    if call := match_skills(text):
        return call
    simple = {"list windows": "list_windows", "list apps": "list_apps",
              "active window": "active_window", "list files": "list_files"}
    if text.lower() in simple:
        return Call("direct", simple[text.lower()], {})
    match = re.fullmatch(r"list files (?:in|under) (.+)", text, re.I)
    if match:
        return Call("direct", "list_files", {"path": match[1].strip("'\x22")})
    pages = "|".join(re.escape(name) for name in sorted(SETTINGS_PAGES, key=len, reverse=True))
    match = re.fullmatch(rf"(?:open|show|go to) (?:the )?({pages}) settings", text, re.I)
    if match:
        return Call("direct", "open_settings", {"page": match[1].lower()})
    if call := (match_undo(text) or match_everyday(text) or match_extras(text) or match_watch(text)
                or match_document(text) or match_forms(text)
                or (not _ON_A_SITE.search(text) and match_research(text))  # "... on Wikipedia" opens the site
                or match_navigation(text) or match_office(text) or match_device(text) or _arrange_command(text)
                or match_window_state(text) or match_extras_late(text) or match_browser(text, None)):
        return call
    if call := _file_command(text):
        return call
    if (len(text.split()) <= INFO_MAX_WORDS and not INFO_CHANGES.search(text)
            and not _NOT_ABOUT_THIS_PC.search(text.rstrip("?"))):
        for topic, pattern in INFO_TOPICS.items():
            if re.search(pattern, text, re.I):
                return Call("direct", "system_info", {"topic": topic})
    note = (r"(?:add to (?:my )?notes|(?:take|make) a note|note(?: down| that)?|jot down)[:, ]+"
            r"(?!(?:of )?(?:this|that|it)$)(.+)")
    match = re.fullmatch(note, text, re.I)
    if match:
        return Call("direct", "note_add", {"text": match[1].strip()})  # one list of notes, whichever way it is said
    mouse = _mouse_command(text)
    if mouse:
        return mouse
    lookup = _web_lookup(text)
    if lookup:
        return lookup
    if re.fullmatch(r"(?:system report|health check|how is my (?:computer|pc|laptop) doing|"
                    r"check my (?:computer|system|pc|laptop))", text, re.I):
        return Call("direct", "system_report", {})
    name = r"""['"]?([\w./\\ -]+?\.\w{1,5})['"]?"""
    if found := re.fullmatch(r"(?:search|look through) (?:my |the )?files for ['\"]?(.+?)['\"]?|"
                             r"which files (?:mention|contain|say) ['\"]?(.+?)['\"]?", text, re.I):
        return Call("direct", "find_files", {"query": found[1] or found[2], "content": True})
    by_name = (r"(?:find|search for|look for) (?:my |the )?files? (?:named|called) ['\"]?([\w. -]+?)['\"]?",
               r"(?:find|search for|look for|where is|where's) (?:my |the )?['\"]?([\w. -]+?\.\w{2,5})['\"]?",
               r"(?:find|search for|look for) (?:my |the )?['\"]?([\w -]+?)['\"]? files")
    for pattern in by_name:
        if found := re.fullmatch(pattern, text, re.I):
            return Call("direct", "find_files", {"query": found[1]})
    if found := re.fullmatch(rf"(?:how (?:big|large) is|how many (?:words|lines) (?:are )?in|word count (?:of|for)|"
                             rf"tell me about (?:the )?file|info (?:on|about)) {name}", text, re.I):
        return Call("direct", "file_info", {"path": found[1]})
    reading = r"what(?:'s| is) (?:on|in) (?:my|the) clipboard|(?:read|show|paste) (?:me )?my clipboard"
    if re.fullmatch(reading, text, re.I):
        return Call("direct", "clipboard", {"action": "read"})
    if re.fullmatch(r"clear (?:my |the )?clipboard", text, re.I):
        return Call("direct", "clipboard", {"action": "clear"})
    match = re.fullmatch(r"(?:copy|put) (['\"]?)(.+?)\1 (?:to|on|onto|into) (?:my |the )?clipboard", text, re.I)
    if match:
        return Call("direct", "clipboard", {"action": "set", "text": match[2]})
    if step := _BRIGHTNESS_STEP.fullmatch(text):
        up = step[1].lower() in {"increase", "raise", "turn up"}
        return Call("direct", "brightness", {"action": "up" if up else "down"})
    match = re.fullmatch(r"(?:(?:turn )?(?:the )?brightness (up|down)|make (?:it|the screen) (brighter|dimmer|darker)|"
                         r"(?:set )?(?:the )?brightness (?:to )?(\d{1,3}) ?(?:%|percent)?)"
                         r"(?: a (?:bit|little))?", text, re.I)
    if match:
        if match[3]:
            return Call("direct", "brightness", {"action": "set", "level": int(match[3])})
        return Call("direct", "brightness", {"action": "up" if (match[1] or match[2]).lower() in {"up", "brighter"}
                                             else "down"})
    folder = re.fullmatch(r"(?:open|show|go to)(?: my| the)? (downloads|documents|desktop|pictures|music|videos)"
                          r"(?: folder)?", text, re.I)
    if folder:
        return Call("direct", "open_folder", {"name": folder[1].lower()})
    if re.fullmatch(r"(?:read|show|open) (?:me )?my notes", text, re.I):
        return Call("direct", "note_find", {})
    if re.fullmatch(r"(?:take|grab|capture)(?: a)? screenshot|screenshot", text, re.I):
        return Call("direct", "save_screenshot", {})
    if re.fullmatch(r"lock (?:the |my )?(?:computer|pc|screen|laptop)", text, re.I):
        return Call("direct", "lock_screen", {})
    names = "|".join(map(re.escape, SITES))
    site = re.fullmatch(rf"(?:open|go to|launch|show me)(?: the)? ({names})(?: website| site)?", text, re.I)
    if site:
        return Call("direct", "open_url", {"url": "https://" + SITES[site[1].lower()]})
    for phrase, key in VOLUME_PHRASES.items():
        if re.fullmatch(phrase, text, re.I):
            return Call("direct", "media_key", {"key": key})
    # A search or website the user asked for opens in their own browser. A request that also names an output
    # file is a workflow, not a browser command.
    saving = rf"[\w./\\-]+\.(?:{FILE_TYPES})\b"
    match = re.fullmatch(r"(?:search|google|look up)(?: the (?:web|internet))?(?: for)? (.+)", text, re.I)
    if match and not re.search(saving, text):
        return Call("direct", "open_url", {"url": "https://duckduckgo.com/?" + urlencode({"q": match[1]})})
    site = r"(?:[a-z0-9-]+\.)+(?:com|org|net|io|co|dev|edu|gov)(?:/\S*)?"
    match = re.fullmatch(rf"(?:go to|open) (?:the )?(?:website )?({site})", text, re.I)
    if match:
        return Call("direct", "open_url", {"url": "https://" + match[1]})
    match = re.fullmatch(rf"(?:open|launch) ({APP_NAME})", text, re.IGNORECASE)
    if match and not re.search(r"\b(?:then|and)\b", match.group(1), re.I):
        if key_phrase(text) in OPENED_BY_KEY:  # "open a new tab" is Ctrl+T, not an application
            return None
        target = re.sub(r"^(?:the|my) ", "", match.group(1).strip(), flags=re.I)
        if target.startswith(("https://", "http://")):
            return Call("direct", "browse", {"url": target})
        return Call("direct", "open_app", {"app": target})
    match = re.fullmatch(r"save (?:the )?text of (https?://\S+) (?:as|to) (\S+)", text, re.IGNORECASE)
    if match:
        return Call("direct", "save_page_text", {"url": match[1], "path": match[2].strip("'\x22")})
    match = re.fullmatch(r"(?:set )?volume(?: to)? (\d{1,3})%?", text, re.IGNORECASE)
    if match:
        return Call("direct", "volume", {"level": int(match.group(1))})
    return None
