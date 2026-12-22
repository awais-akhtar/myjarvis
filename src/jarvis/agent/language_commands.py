"""Spoken text help: "translate this to Urdu", "summarise what I selected", "make this more polite"."""
import re

from ..models.types import Call
from ..tools.language_help import REWRITES

LANGUAGE_ACTIONS = {"text_help"}
_THIS = r"(?:this|that|it|the selection|the selected text|what (?:i|I) (?:selected|highlighted)|the highlighted text)"
_REPLACE = r"(?:\s+(?:and|then)\s+(?:replace|swap) it(?: with it)?)?"
_ACTIONS = (("summarize", rf"(?:summari[sz]e|sum up|give me the gist of) {_THIS}"),
            ("explain", rf"(?:explain|what does) {_THIS}(?: mean)?"),
            ("fix", rf"(?:fix|correct|proofread|check) (?:the )?(?:spelling|grammar|typos|mistakes)?"
                    rf"(?: (?:in|of))? {_THIS}"))


def match_language(text: str) -> Call | None:
    text = text.strip().rstrip(".!?")
    swap = bool(re.search(r"\b(?:and|then) (?:replace|swap) it$", text, re.I))
    text = re.sub(_REPLACE + r"$", "", text, flags=re.I)
    if found := re.fullmatch(rf"translate {_THIS} (?:in)?to ([a-z][a-z -]{{1,30}})", text, re.I):
        return Call("direct", "text_help", {"action": "translate", "language": found[1].strip().lower(),
                                            "replace": swap})
    for action, pattern in _ACTIONS:
        if re.fullmatch(pattern, text, re.I):
            return Call("direct", "text_help", {"action": action, "replace": swap})
    style = "|".join(REWRITES)
    softener = r"(?: sound)?(?: a bit| a little| much)?(?: more)?"
    if found := re.fullmatch(rf"(?:make|rewrite|reword) {_THIS}{softener} ({style})", text, re.I):
        return Call("direct", "text_help", {"action": "rewrite", "style": found[1].lower(), "replace": swap})
    return None
