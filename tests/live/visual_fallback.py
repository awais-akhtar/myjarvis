"""Exercise local vision on a custom-drawn control without an accessible label."""
import contextlib
import os
import subprocess
import tempfile
from pathlib import Path
from uuid import uuid4

from support import wait_for

from jarvis.models.vision import VisionModel
from jarvis.tools import desktop
from jarvis.tools.control_session import ControlSession
from jarvis.tools.screen import ScreenSession

ROOT = Path(__file__).resolve().parents[2]
CLICK_ATTEMPTS = 3


def main():
    if os.name != "nt":
        raise SystemExit("Interactive Windows is required")
    with tempfile.TemporaryDirectory(dir=ROOT / ".jarvis") as directory:
        state_path = Path(directory) / "clicked.txt"
        title = f"Jarvis visual test {uuid4().hex[:8]}"
        process = subprocess.Popen(
            ["powershell.exe", "-NoProfile", "-ExecutionPolicy", "Bypass",
             "-File", str(ROOT / "tests/live/fixtures/visual_fixture.ps1"),
             "-Title", title, "-StatePath", str(state_path)],
            creationflags=subprocess.CREATE_NO_WINDOW, stdout=subprocess.DEVNULL)
        handle = None
        model = None
        try:
            handle = wait_for(lambda: next(
                (w["handle"] for w in desktop.list_windows() if w["title"] == title), None))
            controls = ControlSession()
            screen = ScreenSession(controls)
            model = VisionModel()

            def locate(image, label, width, height):
                point = model.locate(image, label, width, height)
                print("Visual candidate:", width, height, point, flush=True)
                return point

            for attempt in range(1, CLICK_ATTEMPTS + 1):
                desktop.window_action(handle, "focus")
                observed = controls.observe(handle)
                assert all(c["name"].casefold() != "launch" for c in observed["controls"])
                snapshot = screen.capture()
                try:
                    click = screen.locate_click(snapshot["snapshot"], "Launch", locate)
                    break
                except ValueError as exc:
                    # Another application may take focus between capture and click: capture again.
                    print(f"Attempt {attempt}: {exc}", flush=True)
                    if attempt == CLICK_ATTEMPTS:
                        raise
            wait_for(lambda: state_path.is_file() and
                     state_path.read_text(encoding="utf-8-sig").strip() == "activated")
            print("PASS vision click on custom-drawn control", click["visual_change"], flush=True)
        finally:
            if model:
                model.close()
            if handle:
                with contextlib.suppress(Exception):
                    desktop.window_action(handle, "close")
            try:
                process.wait(timeout=5)
            except subprocess.TimeoutExpired:
                process.terminate()
                process.wait(timeout=5)


if __name__ == "__main__":
    main()
