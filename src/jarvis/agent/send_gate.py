"""Nothing is sent, posted or submitted until what will go out has been read back and the person has said yes.

The gate sits in front of every tool call. A call that would send (the Send button, Ctrl+Enter, Enter in a chat
window) is held, the words in the box are read back, and the next thing said decides: yes sends, no drops it, and
anything else drops it too, so a stale "yes" later cannot send an old message. It does not look at the approval
setting: "allow everything" never covers sending.
"""
import re
import time

from ..models.types import Call

SEND_BUTTON = re.compile(r"(?:send|send (?:message|email|mail|now|reply)|post|post (?:now|reply)|submit|publish|tweet|"
                         r"share|reply|send it)", re.I)
_YES = re.compile(r"(?:yes|yeah|yep|yup|sure|okay|ok|confirm|confirmed|go ahead|do it|send it|send|post it|"
                  r"yes please|yes send it|that'?s right|correct)", re.I)
_NO = re.compile(r"(?:no|nope|nah|cancel|stop|wait|not yet|don'?t|do not|never ?mind|hold on|no thanks)", re.I)
_ENTER_KEYS = {"enter", "return"}
TTL_SECONDS = 90
SHOWN = 240


class SendGate:
    def __init__(self, read, title, chats, clock=time.monotonic):
        """``read()`` gives the words in the box being typed in, ``title()`` the front window's title."""
        self._read, self._title, self._chats, self.clock = read, title, chats, clock
        self.pending: Call | None = None
        self._since = 0.0
        self._released: Call | None = None

    def is_send(self, call: Call) -> bool:
        arguments = call.arguments
        if call.name == "steer_send":
            return True
        keys = str(arguments.get("key", "")).lower()
        if call.name == "press_key" and keys == "ctrl+enter":
            return True
        if call.name in {"steer_enter", "press_key"} and (call.name == "steer_enter" or keys in _ENTER_KEYS):
            return bool(self._chats.search(self._title()))
        if call.name in {"steer_click", "control_action", "screen_click", "locate_click"}:
            return any(isinstance(v, str) and SEND_BUTTON.fullmatch(v.strip()) for k, v in arguments.items()
                       if k in {"text", "name", "query", "label"})
        return False

    def holds(self, call: Call) -> str:
        """What to say instead of running ``call``, or "" when it is not a send or has just been confirmed."""
        if call is self._released:
            self._released = None
            return ""
        return self.hold(call) if self.is_send(call) else ""

    def hold(self, call: Call) -> str:
        self.pending, self._since = call, self.clock()
        words = self._read()
        shown = (words[:SHOWN] + ("..." if len(words) > SHOWN else "")) if words else ""
        where = re.sub(r"\s+", " ", self._title()).strip()[:50]
        if not shown:
            return (f"I cannot read what is in the box in {where}. Say yes to send it anyway, or no to cancel.")
        return f"Ready to send from {where}: \"{shown}\". Say yes to send it, or no to cancel."

    def answer(self, text: str) -> str:
        """"yes" or "no" for the pending send; anything else cancels it and gives "". "" too when none is waiting."""
        if self.pending is None:
            return ""
        fresh = self.clock() - self._since <= TTL_SECONDS
        text = re.sub(r"[.!?,]+$", "", text.strip())
        if fresh and _YES.fullmatch(text):
            return "yes"
        if not fresh or not _NO.fullmatch(text):
            self.pending = None
            return ""
        self.pending = None
        return "no"

    def release(self) -> Call:
        call, self.pending, self._released = self.pending, None, self.pending
        return call
