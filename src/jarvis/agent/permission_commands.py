"""Spoken changes to the permission policy; the loop asks for approval when a change loosens it."""
import re

from ..models.types import Call

_TIER = re.compile(r"(?:set|change|switch) (?:my )?permissions? (?:to|mode to) "
                   r"(ask everything|normal|trusted routine|trusted)", re.I)
_DENY = re.compile(r"(?:never touch|don'?t (?:touch|control)|do not (?:touch|control)|stay away from) (.+)", re.I)
_ALLOW = re.compile(r"allow (.+?) again|you can (?:touch|control) (.+?) again", re.I)
_GROUP = re.compile(r"(disable|enable) (power controls|file deletion)", re.I)
_SHOW = re.compile(r"what are my permissions|show (?:my )?permissions|list (?:my )?permissions", re.I)


def match_permission(text: str) -> Call | None:
    text = re.sub(r"[.?!]+$", "", text.strip())
    if found := _TIER.fullmatch(text):
        tier = found[1].lower().replace(" ", "-")
        tier = "trusted-routine" if tier == "trusted" else tier
        return Call("direct", "permissions", {"action": "tier", "value": tier})
    if found := _GROUP.fullmatch(text):
        return Call("direct", "permissions", {"action": found[1].lower(), "value": found[2].lower()})
    if found := _DENY.fullmatch(text):
        return Call("direct", "permissions", {"action": "deny_app", "value": found[1].strip()})
    if found := _ALLOW.fullmatch(text):
        return Call("direct", "permissions", {"action": "allow_app", "value": (found[1] or found[2]).strip()})
    if _SHOW.fullmatch(text):
        return Call("direct", "permissions", {"action": "show", "value": ""})
    return None

