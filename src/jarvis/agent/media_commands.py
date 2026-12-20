"""Spoken picture and accessibility commands, read by rules."""
import re

from ..models.types import Call

_ACTIVE = r"(?:this|the|my|the active|the current|the front|active|current) window"
_TAKE = r"(?:(?:take|grab|capture)(?: me)?(?: a)? )?"
_CLIP = r"(?:to|onto|on) (?:the |my )?clipboard"
_PICTURE = r"(?:image|picture|photo)"
_RECENT = rf"(?:(?:the|my|this|that) )?(?:(?:newest|latest|last|most recent) )?{_PICTURE}"
_FILE = r"[\w()' .-]+?\.(?:png|jpe?g|webp|bmp|gif)"
_WHICH = rf"({_RECENT}|{_FILE})"
_FORMAT = r"(jpe?g|png|webp)"
_SIZE = r"(?:(\d{1,5}) ?(?:pixels?|px)(?: wide)?|(\d{1,3}) ?(?:%|percent))"
_TOOL = r"(?:the |my )?(magnifier|on[- ]?screen keyboard|screen keyboard)"


def _named(which: str) -> str:
    """A file name as said, or empty for "the newest picture"."""
    return "" if re.fullmatch(_RECENT, which, re.I) else which


def match_media(text: str) -> Call | None:
    text = re.sub(r"[.?!]+$", "", text.strip())

    def found(pattern):
        return re.fullmatch(pattern, text, re.I)

    def call(name, /, **arguments):
        return Call("direct", name, arguments)

    if found(rf"{_TAKE}screenshot (?:of )?{_ACTIVE}|(?:screenshot|capture) (?:just |only )?{_ACTIVE}"):
        return call("window_screenshot")
    if found(rf"{_TAKE}screenshot {_CLIP}|copy (?:a |the )?screenshot {_CLIP}|"
             rf"copy (?:the |my )?screen {_CLIP}"):
        return call("screenshot_to_clipboard")
    if found(r"what(?:'s| is)? (?:the )?colou?r(?: is)? (?:this|here|(?:under|at) (?:the |my )?"
             r"(?:mouse|cursor|pointer)(?: pointer)?)|what colou?r am i pointing at"):
        return call("pointer_colour")
    if match := found(rf"resize {_WHICH} to {_SIZE}(?: (?:as|in) {_FORMAT})?"):
        arguments = {"name": _named(match[1])}
        arguments.update({"width": int(match[2])} if match[2] else {"percent": int(match[3])})
        if match[4]:
            arguments["format"] = match[4].lower()
        return call("convert_image", **arguments)
    if match := found(rf"(?:convert|save) {_WHICH} (?:to|as|into) (?:a )?{_FORMAT}"):
        return call("convert_image", name=_named(match[1]), format=match[2].lower())
    if match := found(rf"(?:combine|merge|join|put) (?:the |my )?(?:(?:last|newest|latest) )?(\d{{1,2}} )?"
                      rf"(?:(?:last|newest|latest) )?{_PICTURE}s (?:in|into|to) (?:a |one |a single )?pdf"):
        return call("images_to_pdf", **({"count": int(match[1])} if match[1] else {}))
    if match := found(rf"(?:combine|merge|join|put) ({_FILE}(?:(?:,(?: and)?| and) {_FILE})*) "
                      r"(?:in|into|to) (?:a |one |a single )?pdf"):
        return call("images_to_pdf", names=match[1])
    if found(r"(?:restore|bring back|put back) (?:the |my )?(?:previous |old |last )?(?:desktop )?wallpaper"):
        return call("set_wallpaper", name="previous")
    wallpaper = r"(?:the |my )?(?:desktop )?(?:wallpaper|desktop background)"
    if match := (found(rf"(?:set|change) {wallpaper} to (.+)")
                 or found(rf"(?:set|use|make) ({_RECENT}|{_FILE}) (?:as )?{wallpaper}")):
        return call("set_wallpaper", name=_named(match[1]))
    if match := found(rf"(?:(open|start|show|turn on|enable)|(close|stop|hide|turn off|disable)) {_TOOL}|"
                      rf"turn {_TOOL} (?:(on)|off)"):
        tool = match[3] or match[4]
        opening = bool(match[1] or match[5])
        return call("accessibility_tool", tool="magnifier" if tool.lower() == "magnifier" else "keyboard",
                    action="open" if opening else "close")
    if match := found(rf"(?:image|picture|photo) (?:info|size|dimensions)(?: (?:for|of) {_WHICH})?|"
                      rf"(?:what are the |what's the |what is the )?(?:dimensions|resolution) of {_WHICH}|"
                      rf"what size is {_WHICH}"):
        which = match[1] or match[2] or match[3]
        return call("image_info", name=_named(which) if which else "")
    return None
