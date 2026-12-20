"""Save the document in the foreground application through its own Save As dialog."""
import contextlib
import re
import time
from pathlib import Path

from ..util.waiting import wait_until
from . import desktop

# Office opens a Backstage screen for Ctrl+S on a new file. Every other application is sent Save As directly:
# Jarvis opens documents under a file name (Notepad's temp file, for one), so Ctrl+S would save in place, silently.
# Unlicensed Office adds a note in brackets, as in "Document1 - Word (Product Activation Failed)".
BACKSTAGE_TITLE = re.compile(r"[-–—] (?:Word|Excel|PowerPoint)(?: \([^)]*\))?$")
SCREEN_TIMEOUT = 15
SETTLE_SECONDS = 0.6
WRITE_TIMEOUT = 20


class Documents:
    """Drive Save As for applications that use a Backstage screen (Office) or open the dialog directly."""

    def __init__(self, workspace, controls):
        self.workspace = workspace
        self.controls = controls

    def save_as(self, handle: int, path: str):
        """Save the document in window ``handle`` to ``path`` inside the workspace, then verify the file exists."""
        target = self.workspace.resolve(path)
        if target.exists():
            raise ValueError("That file already exists; choose a new name")
        if not target.parent.is_dir():
            raise ValueError("The destination folder does not exist")
        existing = {w["handle"] for w in self._save_dialogs()}
        desktop.window_action(handle, "focus")
        title = next((w["title"] for w in desktop.list_windows() if w["handle"] == handle), "")
        desktop.press_key(handle, "ctrl+s" if BACKSTAGE_TITLE.search(title) else "ctrl+shift+s")
        dialog = wait_until(lambda: self._dialog(handle, existing), SCREEN_TIMEOUT, "The Save As dialog did not open")
        # The name goes in before the type is chosen: choosing a type keeps the typed name and only swaps its extension,
        # while a name typed afterwards is ignored and the dialog saves its own default, Untitled.
        self.controls.act_named(dialog["handle"], "File name:", "set_text", str(target))
        self._choose_type(dialog["handle"], target.suffix)
        if Path(self._typed_name(dialog["handle"])).name.casefold() != target.name.casefold():
            raise ValueError("The Save As dialog did not keep the file name")  # saving now would use another name
        self.controls.act_named(dialog["handle"], "Save", "invoke")
        wait_until(target.exists, WRITE_TIMEOUT, "The application did not write the file")
        wait_until(lambda: self._settled(target), WRITE_TIMEOUT, "The application left the file empty or unfinished")
        return {"saved": self._relative(target), "verified": True, "say": f"Saved {target.name}."}

    @staticmethod
    def _typed_name(dialog: int) -> str:
        """What the dialog's file name box holds right now."""
        from pywinauto import Desktop
        box = Desktop(backend="uia").window(handle=dialog).child_window(title="File name:", control_type="Edit")
        return box.wrapper_object().get_value() if box.exists(timeout=1) else ""

    @staticmethod
    def _choose_type(dialog: int, suffix: str):
        """Select the "Save as type" entry that matches the file name's extension.

        Some applications, Paint among them, save in the format selected in the box and ignore the typed extension,
        which leaves a HEIF picture inside a file named .png. A box that has no matching entry is left alone.
        """
        from pywinauto import Desktop
        spec = Desktop(backend="uia").window(handle=dialog).child_window(title="Save as type:", control_type="ComboBox")
        if not spec.exists(timeout=1):
            return
        wanted = f"*{suffix.lower()}"
        combo = spec.wrapper_object()
        with contextlib.suppress(Exception):  # the dialog still works with its default type
            combo.expand()
            time.sleep(0.4)  # the entries exist only while the list is open
            entries = combo.descendants(control_type="ListItem")
            match = next((e for e in entries if wanted in re.split(r"[;,() ]+", e.window_text().lower())), None)
            if match:
                match.select()
            combo.collapse()
            time.sleep(SETTLE_SECONDS)  # the dialog rewrites the name box when the type changes

    @staticmethod
    def _settled(target: Path) -> bool:
        """True once the file holds data and its size has not changed for a moment, so it is fully written."""
        size = target.stat().st_size
        time.sleep(SETTLE_SECONDS)
        return size > 0 and target.stat().st_size == size

    @staticmethod
    def _save_dialogs():
        return [w for w in desktop.list_windows() if w["title"].casefold() == "save as"]

    def _dialog(self, handle, existing):
        """A Save As dialog that was not open before, opening it from the Backstage Browse button if needed."""
        dialog = next((w for w in self._save_dialogs() if w["handle"] not in existing), None)
        if dialog:
            return dialog
        with contextlib.suppress(ValueError):  # no Backstage screen yet; the caller keeps polling
            self.controls.act_named(handle, "Browse", "invoke")
        return None

    def _relative(self, target: Path) -> str:
        return str(target.relative_to(self.workspace.root))
