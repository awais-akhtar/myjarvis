"""Tool implementations that need the workspace, data directory or stop controls."""
import json
import os
import re
from pathlib import Path
from urllib.parse import urlsplit

from ..security.process import ProcessPolicy, run_process
from ..security.redaction import redact_text
from . import desktop
from .system import Workspace

COMMAND_TIMEOUT_SECONDS = 60
COMMAND_OUTPUT_LIMIT_BYTES = 16000
BROWSER_TIMEOUT_SECONDS = 15
TEXT_EXTENSIONS = (".txt", ".md")
# Pages that ask for a human check. Jarvis never completes these; it stops and hands the page to the user.
HUMAN_CHECK = re.compile(r"complete the following challenge|bots use|are you (?:a )?(?:human|robot)|captcha|"
                         r"verify (?:that )?you(?:'re| are) (?:a )?human|unusual traffic", re.I)
MAX_URL_CHARS = 2000
POWERSHELL = ("powershell.exe", "-NoProfile", "-NonInteractive", "-Command")
READ_ONLY_QUERIES = {
    "Get-Date": r"date|time|clock|today",
    "Get-TimeZone": r"time ?zone",
    "Get-Culture": r"region(?:al)?|locale|culture",
    "Get-UICulture": r"language|ui culture",
    "Get-PSDrive -PSProvider FileSystem": r"drives?|disk|storage|space",
    "Get-Volume": r"volumes?|drives?|disk|storage",
    "Get-Printer": r"printers?|printing",
}


def routine_query(argv: str) -> bool:
    """Match the complete argument vector. Extra flags, pipelines and substitutions require review."""
    try:
        command = json.loads(argv)
    except (TypeError, ValueError):
        return False
    return (isinstance(command, list) and len(command) == len(POWERSHELL) + 1
            and command[:-1] == list(POWERSHELL) and isinstance(command[-1], str)
            and command[-1] in READ_ONLY_QUERIES)


def _json_list(text: str, label: str, item_type: type) -> list:
    value = json.loads(text)
    if not isinstance(value, list) or not all(isinstance(item, item_type) for item in value):
        raise ValueError(label)
    return value


class HostActions:
    """Bind stop and pause signals to the tools that act on the machine."""

    def __init__(self, workspace, data_dir=None, stop=None):
        self.workspace = Path(workspace)
        self.data_dir = data_dir or Path.home() / ".jarvis"
        self.stop = stop

    @property
    def cancel_event(self):
        return self.stop.event if self.stop else None

    def input_text(self, handle, action, x=0, y=0, text="", amount=0):
        if action not in {"type", "scroll", "draw"}:
            raise ValueError("Use screen_click or control_action for clicks")
        if desktop.active_window()["handle"] != handle:
            desktop.window_action(handle, "focus")
        return desktop.input_action(handle, action, x, y, text, amount, self.cancel_event,
                                    self.stop.paused if self.stop else None)

    def press_key(self, handle, key):
        if desktop.active_window()["handle"] != handle:
            desktop.window_action(handle, "focus")
        if key == "ctrl+s" and self.stop:
            with self.stop.allow_ctrl_s():
                return desktop.press_key(handle, key)
        return desktop.press_key(handle, key)

    def browse(self, url, actions="[]"):
        from .browser import BrowserRuntime
        steps = _json_list(actions, "Browser actions must be a JSON array of objects", dict)
        return BrowserRuntime(self.data_dir).run(
            url, actions=steps, approved=True, timeout_seconds=BROWSER_TIMEOUT_SECONDS,
            cancel_event=self.cancel_event)

    @staticmethod
    def _check_url(url):
        parts = urlsplit(url)
        if parts.scheme not in {"http", "https"} or not parts.hostname or parts.username or len(url) > MAX_URL_CHARS:
            raise ValueError("Only plain http or https addresses can be saved")

    def _new_file(self, path, extensions):
        target = Workspace(self.workspace).resolve(path)
        if target.suffix.lower() not in extensions:
            raise ValueError("The file name must end in " + " or ".join(extensions))
        if target.exists():
            raise ValueError("That file already exists; choose a new name")
        if not target.parent.is_dir():
            raise ValueError("The destination folder does not exist")
        return target

    def make_pdf(self, path, text="", source="", url=""):
        """Create a new workspace PDF from exactly one of: text, a workspace text file, or a web page."""
        from .browser import BrowserRuntime
        if sum(map(bool, (text, source, url))) != 1:
            raise ValueError("Supply exactly one of text, source or url")
        if url:
            self._check_url(url)
        target = self._new_file(path, (".pdf",))
        if url:
            BrowserRuntime(self.data_dir).run(url, approved=True, timeout_seconds=BROWSER_TIMEOUT_SECONDS,
                                              cancel_event=self.cancel_event, pdf_path=target)
        else:
            if source:
                origin = Workspace(self.workspace).resolve(source)
                if origin.suffix.lower() not in TEXT_EXTENSIONS:
                    raise ValueError("Only .txt or .md files can be converted to PDF")
                text = origin.read_text(encoding="utf-8-sig")
            from .pdf import compose
            compose(text, target)
        with target.open("rb") as stream:
            valid = stream.read(5) == b"%PDF-"
        return {"saved": str(target.relative_to(self.workspace.resolve())), "verified": valid,
                "say": f"Made {target.name}."}

    def save_page_text(self, url, path):
        """Save the visible text of a web page to a new workspace text file, then read the file back.

        Page text is untrusted data. It is redacted and stored, never interpreted as instructions.
        """
        self._check_url(url)
        target = self._new_file(path, TEXT_EXTENSIONS)
        result = self.browse(url, json.dumps([{"action": "extract_text", "selector": "body"}]))
        text = next((e["text"] for e in result["browser"]["evidence"] if "text" in e), "")
        if not text.strip():
            raise ValueError("The page showed no text")
        if HUMAN_CHECK.search(text[:2000]):
            raise ValueError("Manual action needed. The site is asking for a human check, which only you can "
                             f"complete. Open {url} yourself.")
        target.write_text(redact_text(text), encoding="utf-8")
        saved = target.read_text(encoding="utf-8")
        return {"saved": str(target.relative_to(self.workspace.resolve())), "characters": len(saved),
                "title": result["browser"]["title"], "verified": bool(saved.strip()),
                "say": f"Saved the page text to {target.name}."}

    def run_command(self, argv):
        command = _json_list(argv, "argv must be a nonempty JSON array of strings", str)
        if not command:
            raise ValueError("argv must be a nonempty JSON array of strings")
        routine = routine_query(argv)
        if routine:
            command[0] = str(Path(os.environ["SYSTEMROOT"]) / "System32/WindowsPowerShell/v1.0/powershell.exe")
        policy = ProcessPolicy(timeout_seconds=COMMAND_TIMEOUT_SECONDS,
                               max_output_bytes=COMMAND_OUTPUT_LIMIT_BYTES,
                               allowed_cwd_roots=(self.workspace,))
        result = run_process(command, cwd=self.workspace, policy=policy, cancel_event=self.cancel_event)
        if result.cancelled:
            raise InterruptedError("Command stopped")
        if result.timed_out:
            raise TimeoutError("Command timed out")
        if result.returncode or result.stderr.strip():
            detail = redact_text(result.stderr or result.stdout).strip()[:500]
            raise RuntimeError(detail or f"Command exited with code {result.returncode}")
        if routine:
            output = " ".join(redact_text(result.stdout).split())
            return {"say": output[:800] or "The query returned no results.", "verified": True, "exit_code": 0}
        return {"exit_code": result.returncode, "stdout": redact_text(result.stdout),
                "stderr": redact_text(result.stderr), "timed_out": result.timed_out,
                "cancelled": result.cancelled, "truncated": result.output_truncated}
