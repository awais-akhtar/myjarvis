"""Spoken control of the computer itself: media, volume, brightness, screens, theme, radios and power."""
import re

from ..models.types import Call

PLAYER = r"(?: (?:the )?(?:music|song|video|media|track|movie|player))"
# Pattern, tool, arguments. A bare "stop" is left alone, because it cancels Jarvis itself.
RULES = (
    (rf"(?:play|pause|resume){PLAYER}?|play ?/? ?pause", "media_key", {"key": "playpause"}),
    (rf"stop{PLAYER}", "media_key", {"key": "stop"}),
    (rf"(?:next|skip)(?: (?:this )?(?:song|track|video))|skip{PLAYER}?", "media_key", {"key": "nexttrack"}),
    (r"(?:previous|last) (?:song|track|video)|go back a (?:song|track)", "media_key", {"key": "prevtrack"}),
    (r"mute(?: (?:the )?(?:sound|volume|speakers?|computer))?", "sound", {"action": "mute"}),
    (r"unmute(?: (?:the )?(?:sound|volume|speakers?|computer))?", "sound", {"action": "unmute"}),
    (r"(?:what(?:'s| is) (?:the )?volume|how loud is (?:it|the volume))", "sound", {"action": "get"}),
    (r"(?:max|maximum|full) volume|volume (?:max|full)", "volume", {"level": 100}),
    (r"half volume|volume half", "volume", {"level": 50}),
    (r"what(?:'s| is) (?:the )?brightness", "brightness", {"action": "get"}),
    (r"(?:max|maximum|full) brightness|brightness (?:max|full)", "brightness", {"action": "set", "level": 100}),
    (r"how many (?:screens|monitors|displays)(?: (?:do i have|are (?:there|connected)))?", "screens", {}),
    (r"extend (?:my |the )?(?:display|screen)s?", "display_mode", {"mode": "extend"}),
    (r"(?:duplicate|mirror) (?:my |the )?(?:display|screen)s?", "display_mode", {"mode": "duplicate"}),
    (r"use (?:only )?(?:the )?(?:second|external) (?:screen|monitor)(?: only)?", "display_mode",
     {"mode": "second only"}),
    (r"use (?:only )?(?:the |my )?(?:main|laptop) (?:screen|monitor)(?: only)?", "display_mode",
     {"mode": "main only"}),
    (r"take a screenshot of (?:all (?:my )?|both )(?:screens|monitors)", "save_screenshot", {}),
    (r"(?:sleep|put) (?:the |my )?(?:computer|pc|laptop)(?: to sleep)?|go to sleep", "power", {"action": "sleep"}),
    (r"(?:shut ?down|turn off|power off) (?:the |my )?(?:computer|pc|laptop)", "power", {"action": "shut down"}),
    (r"(?:restart|reboot) (?:the |my )?(?:computer|pc|laptop)", "power", {"action": "restart"}),
    (r"cancel (?:the )?(?:shut ?down|restart|reboot)", "power", {"action": "cancel"}),
    (r"(?:what(?:'s| is) on (?:my |the )?screen|read (?:my |the )?screen(?: to me)?)",
     "read_screen", {}),
    (r"(?:what(?:'s| is) (?:happening|going on)(?: on (?:my |the )?screen)?|understand (?:my |the )?screen|"
     r"is there (?:an|any) error(?: on (?:my |the )?screen)?|what(?:'s| is) wrong(?: here)?)", "understand_screen", {}),
    (r"(?:describe (?:my |the )?screen|look at (?:my |the )?screen|what am i (?:doing|looking at)|what do you see)\??",
     "describe_screen", {}),
)
_COMPILED = tuple((re.compile(pattern, re.I), tool, arguments) for pattern, tool, arguments in RULES)
_LEVEL = re.compile(r"(?:set )?(?:the )?volume (?:to |at )?(\d{1,3})(?: ?%| percent)?", re.I)
_VERB = r"(double[- ]?click|right[- ]?click|click|hover(?: over)?|point (?:at|to))"
_WHICH = r"(?:(first|second|third|fourth|fifth|last) )?"
_NUMBERED = re.compile(rf"(?:{_VERB}|open) (?:on )?number (\d{{1,2}})", re.I)
# "click X" alone means a control; seeing is asked for by naming the word or the screen.
_SEEN = re.compile(rf"{_VERB} (?:on )?(?:the )?{_WHICH}(?:(?:word|words|text) (.+?)|(.+?) on (?:the |my )?screen)",
                   re.I)
_BARE_SEEN = re.compile(
    rf"(double[- ]?click|right[- ]?click|hover over|point (?:at|to)) (?:on )?(?:the )?{_WHICH}(.+?)", re.I)
# Places and positions belong to the plain mouse commands, not to words on screen.
_PLACE = re.compile(r"(?:at |here\b|it\b|this\b|that\b|\d|(?:the )?(?:top|bottom|middle|cent(?:er|re)|left|right)\b)",
                    re.I)
_DRAG = re.compile(r"drag (?:the )?(?:word |text )?(.+?) (?:on)?to (?:the )?(.+?) on (?:the |my )?screen", re.I)
_SCROLL = re.compile(r"scroll (?:(up|down) )?(?:until|till) (?:you (?:see|find) |i (?:see|can see) )?(.+?)"
                     r"(?: (?:appears|shows(?: up)?|is (?:on screen|visible)))?", re.I)
_NUMBERS = re.compile(
    r"(?:show|give me) (?:the )?(?:numbers|click(?:able)? (?:numbers|targets))|number everything|"
    r"(?:(?:put|show|place) (?:labels|numbers) (?:over|on)|label|number) (?:all )?(?:the )?"
    r"(?:clickable )?(?:parts|items|buttons|controls|targets)(?: (?:of|on) (?:my |the )?screen)?", re.I)


def _action(verb: str) -> str:
    verb = verb.lower()
    return ("double" if verb.startswith("double") else "right" if verb.startswith("right")
            else "click" if verb == "click" else "move")


def _pointing(text: str) -> Call | None:
    """Mouse commands aimed by what is seen."""
    if _NUMBERS.fullmatch(text):
        return Call("direct", "show_numbers", {})
    if found := _NUMBERED.fullmatch(text):
        return Call("direct", "click_number", {"number": int(found[2]), "action": _action(found[1] or "click")})
    if found := re.fullmatch(r"open (?:the )?(.+?) on (?:my |the )?screen", text, re.I):
        return Call("direct", "point_at", {"text": found[1], "action": "double"})
    if found := _DRAG.fullmatch(text):
        return Call("direct", "drag_text", {"source": found[1].strip("'\""), "target": found[2].strip("'\"")})
    if found := _SCROLL.fullmatch(text):
        return Call("direct", "scroll_until", {"text": found[2].strip("'\""),
                                               "direction": (found[1] or "down").lower()})
    found = _SEEN.fullmatch(text)
    words = found and (found[3] or found[4])
    if not found:
        found = _BARE_SEEN.fullmatch(text)
        words = found and found[3]
        if found and _PLACE.match(words):
            return None
    if not found:
        return None
    arguments = {"text": words.strip("'\""), "action": _action(found[1])}
    if found[2]:
        arguments["which"] = found[2].lower()
    return Call("direct", "point_at", arguments)


_FIND_SEEN = re.compile(r"(?:find|where is|where's) (?:the )?(.+?) on (?:the |my )?screen", re.I)
_WAIT_SEEN = re.compile(r"(?:wait (?:until|till|for)|tell me when) (.+?) (?:appears|shows(?: up)?)"
                        r"(?: on (?:the |my )?screen)?|wait for (.+?) on (?:the |my )?screen", re.I)
_THEME = re.compile(r"(?:(?:turn on|enable|switch to|use)(?: the)? (dark|light) (?:mode|theme)|"
                    r"(turn off|disable)(?: the)? (dark|light) (?:mode|theme)|(dark|light) mode)", re.I)
_RADIO = re.compile(r"(?:(?:turn|switch) (on|off)(?: the| my)? (wi-?fi|bluetooth)|"
                    r"(?:turn|switch)(?: the| my)? (wi-?fi|bluetooth) (on|off)|"
                    r"is(?: the| my)? (wi-?fi|bluetooth) (?:on|off))", re.I)


_POWER_PLAN = re.compile(
    r"(?:(?:switch|change|set|go) (?:to |(?:my |the )?power plan to )?(?:the )?"
    r"(battery saver|power saver|saver|balanced|high performance|performance)(?: power)?(?: mode| plan)?|"
    r"(?:what|which)(?:'s| is)? (?:power )?(?:plan|power plan|power mode)(?: am i on| is on| is in use)?)", re.I)
_PLAN_WORDS = {"battery saver": "saver", "power saver": "saver", "saver": "saver", "balanced": "balanced",
               "high performance": "performance", "performance": "performance"}


def match_device(text: str) -> Call | None:
    if question := re.fullmatch(r"(?:look at|describe|check) (?:my |the )?screen[,:. ]+(?:and )?(.+)", text, re.I):
        return Call("direct", "describe_screen", {"question": question[1]})
    for pattern, tool, arguments in _COMPILED:
        if pattern.fullmatch(text):
            return Call("direct", tool, dict(arguments))
    if call := _pointing(text):
        return call
    if found := _FIND_SEEN.fullmatch(text):
        return Call("direct", "find_on_screen", {"text": found[1].strip("'\"")})
    if found := _WAIT_SEEN.fullmatch(text):
        return Call("direct", "wait_for_text", {"text": (found[1] or found[2]).strip("'\"")})
    if level := _LEVEL.fullmatch(text):
        return Call("direct", "volume", {"level": int(level[1])}) if int(level[1]) <= 100 else None
    if found := _THEME.fullmatch(text):
        mode = (found[1] or found[3] or found[4]).lower()
        if found[2]:  # turning one theme off means the other one
            mode = "light" if mode == "dark" else "dark"
        return Call("direct", "theme", {"mode": mode})
    if found := _POWER_PLAN.fullmatch(text):
        return Call("direct", "power_plan", {"plan": _PLAN_WORDS.get((found[1] or "").lower(), "")})
    if found := _RADIO.fullmatch(text):
        name = (found[2] or found[3] or found[5]).lower().replace("-", "")
        state = (found[1] or found[4] or "").lower()
        return Call("direct", "radio", {"name": name, "state": state})
    return None
