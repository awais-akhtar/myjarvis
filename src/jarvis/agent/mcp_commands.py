"""Spoken commands for MCP plugins, read by rules.

Calling a tool needs the plain form "use the X plugin tool T with {json}", so a spoken request can never
be stretched into arguments the user did not say.
"""
import re

from ..models.types import Call

_LIST = re.compile(r"(?:list|show|what are)(?: me)?(?: all)?(?: of)?(?: my| the)? (?:plugins|mcp servers)", re.I)
_TOOLS = re.compile(r"what can (?:the |my )?(.+?) (?:plugin|mcp server) do", re.I)
_CALL = re.compile(r"(?:use|ask) (?:the |my )?(.+?) (?:plugin|mcp server)(?: to| tool| with)? ?(?:tool )?"
                   r"([\w.-]+)(?: with (\{.*\}))?", re.I)


def match_mcp(text: str) -> Call | None:
    text = re.sub(r"[.?!]+$", "", text.strip())
    if _LIST.fullmatch(text):
        return Call("direct", "mcp_list_plugins", {})
    if found := _TOOLS.fullmatch(text):
        return Call("direct", "mcp_plugin_tools", {"server": found[1].strip().casefold()})
    if found := _CALL.fullmatch(text):
        return Call("direct", "mcp_call", {"server": found[1].strip().casefold(), "tool": found[2],
                                           "arguments": found[3] or "{}"})
    return None
