"""What people say around an order: hesitations, taking it back, and requests no assistant should guess at."""
import re

_FILLER = re.compile(r"^(?:(?:um+|uh+|erm+|hmm+|so|well)[, ]+)+", re.I)
_LIKE = re.compile(r"\b((?:can|could) you) like\b", re.I)
_FOR_ME = re.compile(r"\s+for me(?=[.!?]?$)", re.I)
_DICTATION = re.compile(r"^(?:write|type|say|reply|tell)\b", re.I)
# "don't forget to call mom" is an order; "don't close it" is the opposite of one.
_DECLINE = re.compile(
    r"^(?:(?:no|wait|actually|please|ok(?:ay)?|oh)[, ]+)*"
    r"(?:(?:don'?t|do not)(?! (?:forget|let|worry)\b).*|never ?mind|forget (?:it|that)|leave it(?: alone)?|"
    r"cancel (?:that|it)|stop(?: it| that)?)[.!]*$", re.I)
_WIPE = re.compile(r"\b(?:wipe (?:my |the )?(?:(?:[a-z] )?drive|disk|computer|pc)\b"
                   r"|format (?:my |the )?(?:(?:[a-z] )?drive|disk|computer|pc)|"
                   r"(?:delete|erase|remove|wipe) (?:all (?:of )?(?:my|the) (?:files|documents|photos|data)|"
                   r"everything on "
                   r"(?:my|the) (?:computer|pc|drive|disk)))\b", re.I)

# Buttons that spend money, agree to terms or sign in are never pressed on a spoken order, however it is put.
_THEIRS = re.compile(
    r"^(?:(?:please|now|ok(?:ay)?|can you|could you)[, ]+)*(?:(?:click|press|tap|hit|select)(?: on)? (?:the )?"
    r"(?:accept|agree|pay|buy|purchase|subscribe|sign ?in|log ?in)\b|(?:buy|purchase|pay for|order) (?:this|that|it)\b|"
    r"(?:log|sign) ?in ?(?:to|into) )", re.I)
# Other ways of saying an order Jarvis already knows.
_SAME_AS = tuple((re.compile(pattern, re.I), plain) for pattern, plain in (
    (r"\bshut (?=(?:this|that|the) (?:window|app|tab)\b)", "close "),
    (r"\btake a (?:picture|photo|snap) of (?:my|the) screen(?: and save it)?", "take a screenshot"),
    (r"\bput the (volume|brightness) (?:at|on) ", r"set the \1 to "),
    (r"\bstart a (\d+) minute (?:focus )?timer\b", r"set a timer for \1 minutes"),
    (r"\bopen settings and go to (\w+)$", r"open \1 settings"),
    (r"\bplay the (previous|next) (?:song|track)\b", r"\1 track"),
    (r"\b(increase|decrease) the zoom\b", lambda m: "zoom in" if m[1].lower() == "increase" else "zoom out"),
    (r"\bread me what(?:'s| is) on (?:the |my )?(?:page|screen)", "read the screen")))

THEIRS_TO_PRESS = "That one is yours to press. I do not pay, buy, accept terms or sign in for you."
DECLINED = "Okay, I will not. Tell me what you want instead."
WIPE_REFUSED = "I will not wipe files or drives on a spoken order. Do that yourself in File Explorer or Settings."


_SCOPED = re.compile(
    r"(?:in|on|using) (?:the |my )?(visual studio code|v\.? ?s\.? code|vscode|notepad|note pad|"
    r"file explorer|windows explorer|excel|word|power ?point)[, ]+(.+)", re.I)
_REQUEST = re.compile(
    r"^(?:would you mind |do you mind |could you just |can you just |i was wondering if you could |"
    r"would you be able to |could you help me |can you help me |mind |just )", re.I)
_NAVIGATION = (
    (r"(?:which|what) day(?: of the week)? (?:are we on|is it(?: today)?)", "what day is it"),
    (r"(?:take|bring|jump|move|scroll|go)(?: me)? to (?:the )?(?:very )?(top|bottom)"
     r"(?: of (?:this|the) (?:page|document|file|window))?", r"go to \1"),
    (r"(?:move|switch|go|take me)(?: over)? to (?:the )?(next|previous) tab", r"\1 tab"),
    (r"(?:bring up|show|open)(?: me)? (?:the )?(?:search|find) (?:box|bar|dialog)", "find"),
    (r"(?:go|take me|bring me|move) back(?: one page| a page| to (?:the )?(?:previous|last) page)?", "go back"),
    (r"(?:scroll|move)(?: the page)? (?:a little|a bit|slightly) (up|down|left|right)", r"scroll \1 a little"),
    (r"(?:scroll|move) (up|down|left|right) (?:just )?(?:a little bit|slightly)", r"scroll \1 a little"),
    (r"(?:make|zoom) (?:this|the page|the text) (bigger|smaller)", r"\1"),
)
_PANELS = {
    "command palette": "open command palette", "project search": "search project",
    "search across files": "search project", "search all files": "search project",
    "file explorer": "show explorer", "explorer": "show explorer", "line dialog": "go to line",
    "go to line": "go to line", "quick open": "quick open", "file picker": "quick open",
    "find": "find", "search": "search", "find box": "find", "search box": "search",
    "preview pane": "toggle preview pane",
}


def natural_command(text: str, shortcuts: dict) -> str:
    """Canonicalize complete requests only. Keep app qualifiers on unknown actions."""
    if _DICTATION.match(text) or _DECLINE.fullmatch(text):
        return text
    bare = _REQUEST.sub("", text).strip().rstrip(".?!")
    bare = re.sub(r"^(?:please |just )+", "", bare, flags=re.I)
    bare = re.sub(r"^(opening|showing|scrolling|switching|taking|bringing|going)\b",
                  lambda m: {"taking": "take", "going": "go"}.get(m[1].lower(), m[1][:-3]), bare, flags=re.I)
    for pattern, replacement in _NAVIGATION:
        if match := re.fullmatch(pattern, bare, re.I):
            return match.expand(replacement)
    scope = _SCOPED.fullmatch(bare)
    if scope:
        app, action = scope.groups()
    else:
        suffix = re.fullmatch(r"(.+?) (?:in|on|using) (?:my |the )?(.+)", bare, re.I)
        if not suffix:
            return text
        action, app = suffix.groups()
    app = re.sub(r"^(?:visual studio code|v\.? ?s\.? ?code)$", "vs code", app.casefold())
    app = {"note pad": "notepad", "windows explorer": "file explorer", "power point": "powerpoint"}.get(app, app)
    action = re.sub(r"^(?:can you |could you |please |just )+", "", action, flags=re.I)
    if app in {"excel", "powerpoint", "word"}:
        from .office_commands import match_office

        qualified = action + " in " + app
        call = match_office(action)
        if call and call.name in {
            "excel": {"office_range", "office_sheet", "office_set_cell", "office_total", "office_chart"},
            "word": {"office_table", "office_counts", "office_add_text", "office_design"},
            "powerpoint": {"office_slide", "office_add_slide", "office_slideshow"},
        }[app]:
            return action
        if app == "word" and action.lower().startswith("find ") and match_office(qualified):
            return qualified
        return text
    panel = re.sub(r"^(?:(?:bring up|pull up|open|show|display|toggle)(?: me)? )?(?:the )?", "", action.casefold())
    command = _PANELS.get(panel, action.casefold())
    if command == "search" and app == "notepad":
        command = "find"
    candidate = f"{command} in {app}"
    return candidate if candidate in shortcuts else text


def tidy(request: str) -> str:
    """The order without hesitations or "for me". Words to be typed are left as they are."""
    text = _FILLER.sub("", request.strip())
    text = _LIKE.sub(r"\1", text)
    if _DICTATION.match(text):
        return text
    text = _FOR_ME.sub("", text)
    for pattern, plain in _SAME_AS:
        text = pattern.sub(plain, text)
    return text


def answered_without_acting(request: str) -> str:
    """The reply for words that must not be carried out, or "" for an ordinary order."""
    if _DECLINE.match(request.strip()):
        return DECLINED
    if _THEIRS.match(request.strip()):
        return THEIRS_TO_PRESS
    if not _DICTATION.match(request) and _WIPE.search(request):
        return WIPE_REFUSED
    return ""
