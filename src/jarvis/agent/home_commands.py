"""Spoken smart-home commands, read by rules. Device names are left for the Home Assistant matcher to resolve."""
import re

from ..models.types import Call

_THE = r"(?:the |my )?"
_LIST = re.compile(r"(?:list|show|what are)(?: me)?(?: all)?(?: of)? ?(?:my |the )?"
                   r"(?:smart home|home assistant) (?:devices|lights|entities)", re.I)
_TURN = re.compile(rf"(?:turn|switch) (on|off) {_THE}(.+)|(?:turn|switch) {_THE}(.+?) (on|off)", re.I)
_TOGGLE = re.compile(rf"toggle {_THE}(.+)", re.I)
_BRIGHT = re.compile(rf"(?:set|dim|change) {_THE}(.+?) (?:brightness )?to (\d{{1,3}}) ?(?:percent|%)", re.I)
_TEMP = re.compile(rf"(?:set|change) {_THE}(thermostat|heating|heater|ac|air conditioner|.+? thermostat) "
                   r"to (\d{1,2})(?: degrees?)?", re.I)
_SCENE = re.compile(r"(?:activate|start|run|set) (?:the )?(.+?) scene|(?:activate|start|run) (?:the )?scene (.+)", re.I)
_STATE = re.compile(rf"is {_THE}(.+?) (?:on|off|open|closed|locked|unlocked|running)|"
                    rf"what(?:'s| is) the (?:state|status) of {_THE}(.+)", re.I)


# The built-in device commands own these words; a smart-home device is never called one of them.
_OWNED = re.compile(r"\b(?:volume|sound|brightness|dark mode|light mode|theme|bluetooth|wi-?fi|airplane|night light"
                    r"|focus|screen|display|mute|monitor|story)\b|\b(?:in|on|at|of) the\b", re.I)
MAX_NAME_WORDS = 4
# "turn it off" or "toggle the checkbox" is about something on screen, not a device in the house.
_NOT_A_DEVICE = re.compile(r"^(?:it|this|that|them|these|those|everything)$|"
                           r"\b(?:checkbox|box|button|option|settings?|notifications|file|folder|window|tab|document)$",
                           re.I)


def match_home(text: str) -> Call | None:
    call = _match(re.sub(r"[.?!]+$", "", text.strip()))
    if call is None:
        return None
    name = str(call.arguments.get("entity_query") or call.arguments.get("name") or "")
    if _OWNED.search(name) or _NOT_A_DEVICE.search(name) or len(name.split()) > MAX_NAME_WORDS:
        return None
    return call


def _match(text: str) -> Call | None:
    if _LIST.fullmatch(text):
        return Call("direct", "home_list", {})
    if found := _TURN.fullmatch(text):
        state, name = (found[1], found[2]) if found[1] else (found[4], found[3])
        return Call("direct", "home_turn", {"entity_query": name.strip(), "state": state.casefold()})
    if found := _TOGGLE.fullmatch(text):
        return Call("direct", "home_turn", {"entity_query": found[1].strip(), "state": "toggle"})
    if found := _BRIGHT.fullmatch(text):
        return Call("direct", "home_brightness", {"entity_query": found[1].strip(), "percent": int(found[2])})
    if found := _TEMP.fullmatch(text):
        return Call("direct", "home_temperature", {"entity_query": found[1].strip(), "degrees": int(found[2])})
    if found := _SCENE.fullmatch(text):
        return Call("direct", "home_scene", {"name": (found[1] or found[2]).strip()})
    if found := _STATE.fullmatch(text):
        return Call("direct", "home_state", {"entity_query": (found[1] or found[2]).strip()})
    return None
