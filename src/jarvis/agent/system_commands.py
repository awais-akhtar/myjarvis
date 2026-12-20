"""Spoken questions and requests about this computer, routed to the system skills."""
import re

from ..models.types import Call

_MY = r"(?:(?:my|the|this) )?"
_PC = r"(?:computer|pc|laptop)"
_TEMP = r"(?:temp|temporary)(?: files| folder)"
_WHAT_IS = r"(?:what(?:'s| is)|which (?:programs?|apps?) (?:is|are))"
RULES = (
    (rf"{_MY}battery report|how long (?:will|does) {_MY}battery last|how much battery (?:time )?(?:do i have|is) left|"
     rf"how much time is left on {_MY}battery", "battery_report", {}),
    (rf"{_MY}(?:disk|drive) (?:space )?report|(?:disk )?space (?:on )?(?:each|every|per|all)(?: my| the)? drives?|"
     rf"how full are {_MY}drives", "disk_report", {}),
    (rf"{_WHAT_IS} (?:slowing(?: down)? {_MY}{_PC}(?: down)?|making {_MY}{_PC} (?:so )?slow)|"
     rf"why is {_MY}{_PC} (?:so )?slow|(?:show (?:me )?)?(?:the )?top (?:programs|processes)", "top_programs", {}),
    (rf"{_WHAT_IS} (?:using|eating|taking) (?:up )?(?:the most |all )?(?:of )?{_MY}(?:memory|ram)",
     "top_programs", {"by": "memory"}),
    (rf"{_WHAT_IS} (?:using|eating|taking) (?:up )?(?:the most |all )?(?:of )?{_MY}(?:cpu|processor)",
     "top_programs", {"by": "cpu"}),
    (rf"{_MY}network (?:report|status|details)|am i connected to (?:a|the) network", "network_report", {}),
    (rf"(?:ping|ping test|check {_MY}ping|internet check|check {_MY}internet(?: speed| delay)?|"
     rf"how(?:'s| is) {_MY}ping|test {_MY}internet)", "ping_check", {}),
    (rf"(?:uptime report|last boot(?: time)?|when did {_MY}{_PC} (?:last )?(?:boot|start)(?: up)?|"
     rf"when was {_MY}last (?:boot|restart))", "uptime_report", {}),
    (rf"(?:check|preview|clean(?: up)?|clear(?: out)?) {_MY}{_TEMP}|how (?:big|large) (?:is|are) {_MY}{_TEMP}",
     "temp_preview", {}),
    (rf"delete {_MY}(?:old )?{_TEMP}", "temp_clean", {}),
)
_COMPILED = tuple((re.compile(pattern, re.I), tool, arguments) for pattern, tool, arguments in RULES)
_HUNG = r"(?:not[- ]responding|frozen|hung|stuck)"
_CLOSE_HUNG = re.compile(
    rf"(?P<verb>force[- ]?close|force[- ]?quit|kill|end|close) (?:the |my |that )?"
    rf"(?:{_HUNG} (?:program|app|application|process)|(?:program|app|application) (?:that(?:'s| is) )?{_HUNG})", re.I)
# A plain "close notepad" belongs to window control, so closing a program needs a stronger word.
_CLOSE_NAMED = re.compile(
    r"(?:(?P<force>force[- ]?close|force[- ]?quit|force[- ]?stop|kill)(?: (?:the )?(?:program|app|process))?|"
    r"(?:close|quit|end) (?:the )?(?:program|process)|close (?:the )?(?:frozen|hung|not[- ]responding|stuck)) "
    r"(?:the |my )?(?P<name>[\w+-]+(?:[ .][\w+-]+){0,3}?)(?: (?:program|app|application|process))?", re.I)
_NOT_NAMES = {"it", "this", "that", "them", "all", "everything", "window", "tab", "timer", "the", "my"}


def match_system(text: str) -> Call | None:
    text = text.strip().rstrip(".?!").strip()
    for pattern, tool, arguments in _COMPILED:
        if pattern.fullmatch(text):
            return Call("direct", tool, dict(arguments))
    if found := _CLOSE_HUNG.fullmatch(text):
        verb = found["verb"].lower()
        return Call("direct", "close_program", {"name": "", "force": verb.startswith("force") or verb == "kill"})
    if found := _CLOSE_NAMED.fullmatch(text):
        if found["name"].split()[0].lower() in _NOT_NAMES:
            return None
        return Call("direct", "close_program", {"name": found["name"], "force": bool(found["force"])})
    return None
