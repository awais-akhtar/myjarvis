"""Spoken requests for the repair and inspection tools."""
import re

from ..models.types import Call

_MY = r"(?:(?:my|the|this) )?"
RULES = (
    (rf"(?:flush|clear|reset|clean|refresh) {_MY}(?:dns|dns cache|name cache)(?: cache)?", "flush_dns", {}),
    (rf"(?:restart|reset|reload|refresh|fix) {_MY}(?:windows )?(?:explorer|taskbar|desktop shell)"
     rf"|{_MY}(?:taskbar|desktop) (?:is )?(?:frozen|stuck|not responding|hung)",
     "restart_explorer", {}),
    (rf"(?:what|which) (?:programs|apps|things) (?:start|run|launch|open)(?: up)? (?:with|when|at) (?:windows|startup|"
     rf"boot|i log in)|(?:list|show)(?: me)? {_MY}(?:startup|start-up|start up) (?:programs|apps|items)",
     "startup_apps", {}),
    (rf"(?:check|show|what is|what's) {_MY}(?:hardware|pc|computer|laptop|hard drive|disk|drive|ssd) health"
     rf"|is {_MY}(?:hard drive|disk|drive|ssd) (?:healthy|ok|okay|failing|dying|going bad)"
     rf"|(?:hardware|drive|disk|battery) health", "hardware_health", {}),
)
_COMPILED = tuple((re.compile(pattern, re.I), tool, arguments) for pattern, tool, arguments in RULES)
_PATH = r"(?P<{}>[A-Za-z]:[\\/][^\"]*?|~[\\/][^\"]*?|[\w.-]+(?:[\\/][\w .-]+)*)"
_SERVICE = re.compile(r"(?:is|check) (?:the )?(?P<name>[\w .-]{2,40}?) service(?: running| ok| working| status)?"
                      r"|(?:status of|state of) (?:the )?(?P<n2>[\w .-]{2,40}?) service", re.I)
_RESTART_SERVICE = re.compile(r"(?:restart|reset) (?:the )?(?P<name>[\w .-]{2,40}?) service", re.I)
_ERRORS = re.compile(r"(?:show|list|what are|tell me)(?: me)?(?: the)? (?:recent|latest|last)? ?(?:windows )?errors?"
                     r"(?: in windows| on my (?:pc|computer|laptop))?|"
                     r"what (?:errors|went wrong|crashed)(?: recently| today)?|"
                     r"why did (?:my|the) (?:pc|computer|laptop) (?:crash|restart|freeze)", re.I)
_EMPTY = re.compile(r"(?:find|show|list|are there any) (?:the )?empty folders? (?:in|inside|under|on) (?:the )?"
                    + _PATH.format("folder"), re.I)
_COMPARE = re.compile(
    r"(?:compare|diff) (?:the )?(?:folders? )?" + _PATH.format("first")
    + r" (?:with|and|to|against) (?:the )?(?:folder )?" + _PATH.format("second")
    + r"|what(?:'s| is) different between " + _PATH.format("a2") + r" and " + _PATH.format("b2"), re.I)
_PORT = re.compile(r"(?:what|which) (?:program |app |process )?(?:is )?"
                   r"(?:using|on|listening (?:on|to)|has) port (\d{1,5})"
                   r"|who(?:'s| is) using port (\d{1,5})|check port (\d{1,5})", re.I)
_HASH = re.compile(r"(?:(sha-?256|sha-?1|sha-?512|md5) |)(?:checksum|hash) (?:of|for) (?:the )?(?:file )?(?P<path>.+)",
                   re.I)
_ALOUD = re.compile(r"read (?:this|that|it|the (?:copied|selected) text|what i copied|my clipboard)"
                    r"(?: out)?(?: aloud| to me| out loud)?|read (?:this|that|it) (?:out )?(?:loud|aloud)|read aloud",
                    re.I)
_READ = re.compile(r"read (?:out|aloud) (?:the words |the text |this: |this )?(?P<text>.{3,})", re.I)


def match_repair(text: str) -> Call | None:
    text = text.strip().rstrip(".?!").strip()
    if match := re.fullmatch(r"(?:diagnose|check|inspect) (?:the )?(?:app|application|program) (.{1,70})", text, re.I):
        return Call("direct", "application_health", {"name": match[1]})
    for pattern, tool, arguments in _COMPILED:
        if pattern.fullmatch(text):
            return Call("direct", tool, dict(arguments))
    if found := _PORT.fullmatch(text):
        return Call("direct", "port_users", {"port": int(next(g for g in found.groups() if g))})
    if found := _HASH.fullmatch(text):
        kind = (found[1] or "sha256").lower().replace("-", "")
        return Call("direct", "file_hash", {"path": found["path"].strip(" \"'"), "algorithm": kind})
    if found := _RESTART_SERVICE.fullmatch(text):
        return Call("direct", "restart_service", {"name": found["name"].strip()})
    if found := _SERVICE.fullmatch(text):
        name = (found["name"] or found["n2"]).strip()
        if name.split()[0].lower() not in {"my", "this", "that", "it", "the"}:
            return Call("direct", "service_status", {"name": name})
    if _ERRORS.fullmatch(text):
        return Call("direct", "recent_errors", {})
    if found := _EMPTY.fullmatch(text):
        return Call("direct", "empty_folders", {"folder": found["folder"].strip()})
    if found := _COMPARE.fullmatch(text):
        first, second = (found["first"], found["second"]) if found["first"] else (found["a2"], found["b2"])
        return Call("direct", "compare_folders", {"first": first.strip(), "second": second.strip()})
    if _ALOUD.fullmatch(text):
        return Call("direct", "read_aloud", {"text": ""})
    if found := _READ.fullmatch(text):
        return Call("direct", "read_aloud", {"text": found["text"]})
    return None
