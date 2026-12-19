"""Drive Word, Excel and PowerPoint on a real desktop: clear nag screens, edit, save and read the file back.

Unlicensed Office shows an activation wizard. The agent closes it only through its own Close button after
approval. Nothing here activates Office, buys it, or enters a product key.
"""
import re
import subprocess
import tempfile
import time
import zipfile
from dataclasses import dataclass
from pathlib import Path

from support import close_owned, new_window, wait_for

from jarvis.agent.dialogs import dismiss_nag_screens
from jarvis.agent.observation import observe
from jarvis.app.factory import create_agent
from jarvis.config import Settings
from jarvis.tools import desktop
from jarvis.tools.control_session import ControlSession

OFFICE = Path(r"C:\Program Files\Microsoft Office\Office16")
TEXT = "Jarvis wrote this line"


@dataclass(frozen=True)
class OfficeApp:
    name: str
    executable: str
    process: str
    arguments: tuple = ()
    blank: str = ""  # start-screen item that opens an empty file
    extension: str = ""
    part: str = ""  # archive member that proves the saved content
    typed: bool = False


APPS = (
    OfficeApp("Word", "WINWORD.EXE", "WINWORD", ("/w",), extension=".docx", part="word/document.xml", typed=True),
    OfficeApp("Excel", "EXCEL.EXE", "EXCEL", blank="Blank workbook", extension=".xlsx",
              part="xl/sharedStrings.xml", typed=True),
    OfficeApp("PowerPoint", "POWERPNT.EXE", "POWERPNT", blank="Blank Presentation", extension=".pptx",
              part="ppt/presentation.xml"),
)


def process_ids(name):
    script = f"(Get-Process {name} -ErrorAction SilentlyContinue).Id -join ','"
    output = subprocess.run(["powershell.exe", "-NoProfile", "-Command", script],
                            capture_output=True, text=True, timeout=30).stdout.strip()
    return {int(pid) for pid in output.split(",") if pid}


def stop_new_processes(name, previous):
    """Stop only the processes this check started."""
    for pid in process_ids(name) - previous:
        subprocess.run(["powershell.exe", "-NoProfile", "-Command", f"Stop-Process -Id {pid} -Force"],
                       capture_output=True, timeout=30)


def document_text(controls, handle):
    document = next(c for c in controls.observe(handle)["controls"] if c["type"] == "Document")
    return controls.targets[document["ref"]].wrapper.iface_text.DocumentRange.GetText(500)


def save_as(controls, handle, target):
    """Ctrl+S opens the Save As screen; its Browse button opens the standard dialog."""
    desktop.window_action(handle, "focus")
    desktop.press_key(handle, "ctrl+s")
    wait_for(lambda: any(c["name"] == "Browse" for c in controls.observe(handle)["controls"]), 15,
             "The Save As screen did not open")
    controls.act_named(handle, "Browse", "invoke")
    dialog = wait_for(lambda: next((w for w in desktop.list_windows() if w["title"] == "Save As"), None), 15,
                      "The Save As dialog did not appear in the window list")
    controls.act_named(dialog["handle"], "File name:", "set_text", str(target))
    controls.act_named(dialog["handle"], "Save", "invoke")
    wait_for(target.exists, 20, "The application did not write the file")


def saved_text(target, part):
    xml = zipfile.ZipFile(target).read(part).decode("utf8")
    return "".join(re.findall(r"<(?:w:t|a:t|t)[^>]*>([^<]*)</(?:w:t|a:t|t)>", xml))


def check_app(agent, app):
    executable = OFFICE / app.executable
    if not executable.is_file():
        print(f"SKIP {app.name}: not installed", flush=True)
        return
    folder = Path(tempfile.mkdtemp(prefix="jarvis-office-"))
    target = folder / f"probe{app.extension}"
    processes, windows = process_ids(app.process), {w["handle"] for w in desktop.list_windows()}
    subprocess.Popen([str(executable), *app.arguments])
    owned = []
    try:
        window = wait_for(lambda: new_window(windows, app.name), 60, f"{app.name} window did not appear")
        handle = window["handle"]
        owned.append((handle, app.name))
        time.sleep(4)
        desktop.window_action(handle, "focus")
        observation, error = observe(agent)
        assert observation, error
        closed = dismiss_nag_screens(agent, observation)
        print(f"INFO {app.name} closed nag screens: {closed}", flush=True)
        time.sleep(1)
        observation, _ = observe(agent)
        assert not observation.blocking, f"Screens still block {app.name}: {observation.blocking}"
        controls = ControlSession()
        desktop.window_action(handle, "focus")
        if app.blank:
            controls.act_named(handle, app.blank, "invoke")
            wait_for(lambda: any(c["type"] in {"Document", "DataGrid"} or c["name"] == "Shapes"
                                 for c in controls.observe(handle)["controls"]), 20,
                     f"{app.name} did not open an empty file")
        if app.typed:
            desktop.input_action(handle, "type", text=TEXT)
            if app.name == "Word":
                wait_for(lambda: TEXT in document_text(controls, handle), 10, "Typed text is not in the document")
            else:
                desktop.press_key(handle, "enter")
        print(f"PASS {app.name} clears nag screens and opens an editable file", flush=True)
        save_as(controls, handle, target)
        content = saved_text(target, app.part) if app.typed else zipfile.ZipFile(target).read(app.part)
        assert content, f"{app.name} saved an empty {app.part}"
        assert not app.typed or TEXT in content, f"{app.name} file holds {content!r}"
        print(f"PASS {app.name} Save As dialog writes a valid file", flush=True)
    finally:
        close_owned(owned)
        stop_new_processes(app.process, processes)
        target.unlink(missing_ok=True)
        folder.rmdir()


def main():
    agent = create_agent(Settings.load(), lambda *_: True)
    failures = []
    for app in APPS:
        try:
            check_app(agent, app)
        except Exception as exc:  # noqa: BLE001 - report every application before failing the run
            failures.append(app.name)
            print(f"FAIL {app.name}: {exc}", flush=True)
    if failures:
        raise SystemExit(f"Failed: {', '.join(failures)}")


if __name__ == "__main__":
    main()
