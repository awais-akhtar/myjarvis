"""Spoken everyday jobs: window layouts, filing, weather, word meanings and focus mode."""
import re

from ..models.types import Call

_NAME = r"['\"]?([\w][\w -]{0,38}?)['\"]?"
_RULES = (
    (rf"save (?:this |my |the )?(?:window )?layout(?: as| called)? {_NAME}", "save_layout", ("name",)),
    (rf"(?:restore|load|bring back|go to) (?:the |my )?(?:window )?layout {_NAME}", "restore_layout", ("name",)),
    (rf"(?:restore|load|bring back) (?:the |my )?{_NAME} (?:window )?layout", "restore_layout", ("name",)),
    (r"(?:list|what are) (?:my )?(?:window )?layouts", "list_layouts", ()),
    (r"show (?:the )?desktop|minimi[sz]e (?:all|every)(?: the)?(?: windows| thing)?|hide all windows",
     "show_desktop", ()),
    (r"(?:switch to |go to )?(?:the )?(next|previous|last) window", "switch_window", ("direction",)),
    (rf"rename (?:this|it|the selected \w+|this \w+) to {_NAME}", "rename_selected", ("new_name",)),
    (r"(?:delete|remove|recycle|trash) (?:this|it|the selected \w+|this \w+)|"
     r"(?:move|send|put) (?:this|it|the selected \w+) (?:to|in) the recycle bin", "recycle_selected", ()),
    (r"copy (?:the |its |this )?(?:full )?(?:file )?path", "copy_path", ()),
    (r"open (?:the )?(?:last|latest|newest|most recent) download(?:ed)?(?: file)?", "open_latest_download", ()),
    (r"empty (?:the )?recycle bin|clear (?:the )?recycle bin", "empty_recycle_bin", ()),
    (r"(?:what(?:'s| is) )?(?:the )?weather (?:like )?(?:in|for|at) ([A-Za-z][A-Za-z .'-]{1,50})", "weather",
     ("city",)),
    (r"(?:define|what does) ([a-z][a-z'-]{1,30})(?: mean)?|(?:the )?meaning of ([a-z][a-z'-]{1,30})", "define",
     ("word",)),
    (r"(?:start |begin |turn on )?focus mode(?: for (\d{1,3}) minutes?)?", "focus_start", ("minutes",)),
    (r"(?:end|stop|turn off|finish) focus(?: mode)?", "focus_stop", ()),
)
_COMPILED = [(re.compile(pattern, re.I), tool, keys) for pattern, tool, keys in _RULES]


def match_everyday(text: str) -> Call | None:
    text = text.strip().rstrip(".!?")
    for pattern, tool, keys in _COMPILED:
        if found := pattern.fullmatch(text):
            values = [g for g in found.groups() if g]
            arguments = {}
            for key, value in zip(keys, values, strict=False):
                arguments[key] = int(value) if key == "minutes" else value.strip()
            if "direction" in arguments:
                arguments["direction"] = {"last": "previous"}.get(arguments["direction"].lower(),
                                                                  arguments["direction"].lower())
            return Call("direct", tool, arguments)
    return None
