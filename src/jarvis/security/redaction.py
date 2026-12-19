"""Secret redaction for text and JSON-like payloads.

Every place that hides a secret uses this module, so a new rule is added here
and not at a call site.
"""

from __future__ import annotations

import re
from typing import Any

PLACEHOLDER = "<redacted>"

_NAMES = r"(?:token|secret|password|passwd|passphrase|api[_-]?key|private[_-]?key|credential)"
# name, optional closing quote, ':' or '=', then a quoted or bare value.
# The name may continue as in SECRET_KEY or AWS_SECRET_ACCESS_KEY; a quoted value may hold escaped quotes.
_ASSIGNMENT_RE = re.compile(
    rf"(?i)({_NAMES}(?:[_-](?:access|key|value))*)([\"']?\s*[:=]\s*)"
    r"""("(?:\\.|[^"\\])*"|'(?:\\.|[^'\\])*'|\S+)"""
)
_BEARER_RE = re.compile(r"(?i)\b(bearer)\s+[A-Za-z0-9._~+/=-]{8,}")
_AUTH_SCHEME_RE = re.compile(r"(?i)\b(authorization\s*[:=]\s*(?:basic|digest))\s+\S+")
_PRIVATE_KEY_RE = re.compile(r"-----BEGIN [A-Z0-9 ]*PRIVATE KEY-----[\s\S]*?(?:-----END [A-Z0-9 ]*PRIVATE KEY-----|\Z)")
_JWT_RE = re.compile(r"\beyJ[A-Za-z0-9_-]{5,}\.[A-Za-z0-9_-]{5,}\.[A-Za-z0-9_-]*")
_URL_USERINFO_RE = re.compile(r"(?i)\b([a-z][a-z0-9+.-]*://)[^\s/@:]*:[^\s/]+@")
# A key is secret by what its name says (substring, case-insensitive).
_SECRET_KEY_RE = re.compile(
    r"(?i)secret|password|passwd|passphrase|token|api[_-]?key|private[_-]?key|credential|authorization"
)
# Counters such as max_tokens are numbers about tokens, not tokens.
_COUNT_KEY_RE = re.compile(r"(?i)tokens|token_(?:count|limit|usage)|(?:count|max|limit)_token")


def redact_text(value: str | bytes, placeholder: str = PLACEHOLDER) -> str:
    """Hide every secret-shaped span of *value*; never raises."""
    text = value.decode("utf-8", errors="replace") if isinstance(value, bytes) else str(value)
    text = _PRIVATE_KEY_RE.sub(placeholder, text)
    text = _JWT_RE.sub(placeholder, text)
    text = _URL_USERINFO_RE.sub(lambda m: f"{m.group(1)}{placeholder}@", text)
    text = _BEARER_RE.sub(lambda m: f"{m.group(1)} {placeholder}", text)
    text = _AUTH_SCHEME_RE.sub(lambda m: f"{m.group(1)} {placeholder}", text)
    return _ASSIGNMENT_RE.sub(lambda m: f"{m.group(1)}{m.group(2)}{placeholder}", text)


def is_secret_key(key: object) -> bool:
    return bool(_SECRET_KEY_RE.search(str(key)))


def redact_payload(value: Any, placeholder: str = PLACEHOLDER, key: str = "") -> Any:
    """Redact a JSON-like structure in place of its shape.

    Strings go through redact_text; any value under a secret-looking key, at
    any depth, is replaced whole. Other scalars pass through, unknown objects
    become redacted strings. Never raises on non-JSON strings.
    """
    if key and is_secret_key(key):
        numeric = isinstance(value, (int, float, bool)) and not isinstance(value, str)
        if value is not None and not (numeric and _COUNT_KEY_RE.search(key)):
            return placeholder
    if isinstance(value, dict):
        return {str(name): redact_payload(item, placeholder, str(name)) for name, item in value.items()}
    if isinstance(value, (list, tuple)):
        return [redact_payload(item, placeholder) for item in value]
    if isinstance(value, (int, float, bool)) or value is None:
        return value
    return redact_text(value, placeholder)
