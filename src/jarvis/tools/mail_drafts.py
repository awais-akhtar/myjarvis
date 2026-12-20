"""Email drafts: build a mailto: link and hand it to the user's own mail app. Nothing is ever sent.

The mail app opens with the recipient, subject and body filled in and the user presses Send themselves.
Because the link travels through the shell, the address is checked against a strict syntax, header-injection
characters (line breaks) are refused, and the whole link is capped, since Windows and mail clients truncate
very long mailto: URLs without warning.
"""
import os
import re
from urllib.parse import quote

MAX_URL = 1900
_ADDRESS = re.compile(r"[A-Za-z0-9._%+\-]{1,64}@[A-Za-z0-9\-]+(?:\.[A-Za-z0-9\-]+)*\.[A-Za-z]{2,}")


def build_mailto(to: str, subject: str = "", body: str = "") -> str:
    """The mailto: URL for one recipient. Raises ValueError for a bad address or an over-long draft."""
    to = to.strip()
    if len(to) > 254 or not _ADDRESS.fullmatch(to):
        raise ValueError("That does not look like a valid email address")
    url = f"mailto:{to}?subject={quote(subject.strip(), safe='')}&body={quote(body.replace(chr(13), ''), safe='')}"
    if len(url) > MAX_URL:
        raise ValueError("That draft is too long for a mail link; shorten the body")
    return url


class MailDrafts:
    def __init__(self, opener=None):
        self._open = opener or getattr(os, "startfile", None)

    def draft_email(self, to: str, subject: str = "", body: str = ""):
        """Open a new message in the default mail app. Needs approval; the user sends it."""
        url = build_mailto(to, subject, body)
        if self._open is None:
            raise ValueError("No mail app can be opened on this system")
        self._open(url)
        return {"say": f"I opened a draft to {to.strip()}. It is not sent; review it and press Send yourself.",
                "verified": True}
