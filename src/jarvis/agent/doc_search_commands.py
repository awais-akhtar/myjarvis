"""Spoken questions about the user's indexed documents, read by rules."""
import re

from ..models.types import Call

_INDEX_FOLDER = re.compile(r"(?:index|scan) (?:the )?folder (.+)", re.I)
_INDEX = re.compile(r"(?:(?:re)?index|scan) (?:my |all my )?(?:documents|files)|index again", re.I)
_STATS = re.compile(r"how many (?:documents|files) (?:have you|did you|are) (?:indexed|index)|"
                    r"how many documents (?:are )?indexed", re.I)
_SEARCH = (
    re.compile(r"search (?:my )?documents for (.+)", re.I),
    re.compile(r"what (?:do|does) my documents say about (.+)", re.I),
    re.compile(r"which (?:file|document) mentions (.+)", re.I),
    re.compile(r"find (?:the|a) (?:file|document) (?:about|on|for) (.+)", re.I),
)


def match_doc_search(text: str) -> Call | None:
    text = re.sub(r"[.?!]+$", "", text.strip())
    if found := _INDEX_FOLDER.fullmatch(text):
        return Call("direct", "index_documents", {"folder": found[1].strip()})
    if _INDEX.fullmatch(text):
        return Call("direct", "index_documents", {"folder": ""})
    if _STATS.fullmatch(text):
        return Call("direct", "document_stats", {})
    for pattern in _SEARCH:
        if found := pattern.fullmatch(text):
            return Call("direct", "search_documents", {"query": found[1].strip()})
    return None
