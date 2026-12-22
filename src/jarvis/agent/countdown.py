"""A few seconds to change your mind before something that cannot be taken back.

A yes already allowed the action; this is the last chance to say no. The countdown runs on the same Stop signal as
everything else, so saying "stop", pressing Ctrl+S, or taking over with the mouse or Escape ends it, and the action is
then not done. It is spoken and shown, never silent, and it adds nothing to actions that can be undone.
"""
import re

from ..models.types import Call

SECONDS = 3
# Whole-file and whole-folder deletion, emptying the bin, and sending. Everything else asks once, or not at all.
FOR_GOOD = {"empty_recycle_bin": "empty the Recycle Bin", "recycle_selected": "delete the selected files",
            "remove_entry": "delete that entry", "macro_delete": "delete that routine",
            "forget_detail": "forget that detail"}
_DELETING_FILES = re.compile(r"delete|remove|erase|wipe|empty", re.I)


def purpose(call: Call, is_send) -> str:
    """What the countdown announces ("send it", "empty the Recycle Bin"), or "" when no countdown is due."""
    if is_send(call):
        return "send it"
    if call.name in FOR_GOOD:
        return FOR_GOOD[call.name]
    if call.name == "file_task" and _DELETING_FILES.search(str(call.arguments.get("action", ""))):
        return "delete those files"
    return ""


class Countdown:
    def __init__(self, stop, announce=None, seconds: int = SECONDS):
        """``announce(text)`` shows and speaks a line; None keeps the countdown silent (tests, scripts)."""
        self.stop, self.announce, self.seconds = stop, announce, seconds
        self.enabled = True

    def allows(self, call: Call, is_send) -> bool:
        """Wait out the countdown for ``call``; False when it was cancelled and must not run."""
        what = purpose(call, is_send)
        if not (what and self.enabled and self.seconds > 0):
            return True
        if self.announce is not None:
            self.announce(f"I will {what} in {self.seconds} seconds. Say stop, or press Escape twice, to cancel.")
        for _ in range(self.seconds):
            if self.stop.event.wait(1):
                return False
        return not self.stop.event.is_set()
