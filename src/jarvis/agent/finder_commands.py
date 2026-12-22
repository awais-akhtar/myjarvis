"""Spoken questions about what Jarvis can do, answered by the tool finder."""
import re

from ..models.types import Call

_JOB = r"(?P<job>.{3,80})"
_ASKS = (r"(?:what|which) tools? (?:could|can|would|will|should) (?:i )?(?:do|help (?:me )?(?:with|to)|handle|"
         r"work out|figure out|solve|be used (?:for|to)|use (?:for|to))|"
         r"(?:which|what) tool (?:is|would be) (?:best )?(?:for|to)|"
         r"(?:find|is there|do you have|do you know|search for)(?: me)?(?: a| any)? tools? "
         r"(?:for|that (?:can|could|does|will)|to)")
_FIND = re.compile(rf"(?:{_ASKS}) {_JOB}", re.I)
_ALL = re.compile(r"what (?:can you do|tools do you have|are your tools|do you know how to do)|"
                  r"list (?:your |all )?tools|what are you able to do|how many tools do you have", re.I)
# A topic is only taken after a question about abilities, so "help with my essay" stays an ordinary request.
_TOPIC = re.compile(rf"(?:what can you do|what tools do you have|which tools do you have) (?:with|for|about|on) {_JOB}",
                    re.I)


def match_finder(text: str) -> Call | None:
    said = text.strip().rstrip(".!? ")
    if found := _FIND.fullmatch(said):
        return Call("direct", "find_tool", {"query": found["job"].strip()})
    if _ALL.fullmatch(said):
        return Call("direct", "tool_help", {})
    if found := _TOPIC.fullmatch(said):
        return Call("direct", "tool_help", {"topic": found["job"].strip()})
    return None
