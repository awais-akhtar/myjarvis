"""Smoke-test distinct Windows app surfaces and close only test-owned windows."""
import os
import subprocess
import tempfile
from pathlib import Path
from uuid import uuid4

from support import close_owned, new_window, wait_for

from jarvis.tools import desktop
from jarvis.tools.control_session import ControlSession


def main():
    if os.name != "nt":
        raise SystemExit("Interactive Windows is required")
    previous = {w["handle"] for w in desktop.list_windows()}
    owned = []
    root = Path(__file__).resolve().parents[2] / ".jarvis"
    root.mkdir(exist_ok=True)
    with tempfile.TemporaryDirectory(dir=root) as temporary:
        folder = Path(temporary) / f"Jarvis-App-Test-{uuid4().hex[:8]}"
        folder.mkdir()
        try:
            subprocess.Popen(["explorer.exe", str(folder)])
            explorer = wait_for(lambda: new_window(previous, folder.name))
            owned.append((explorer["handle"], folder.name))
            desktop.window_action(explorer["handle"], "focus")
            controls = ControlSession().observe(explorer["handle"])["controls"]
            assert controls, "Explorer supplied no accessible controls"
            desktop.press_key(explorer["handle"], "ctrl+l")
            desktop.input_action(explorer["handle"], "type", text=str(folder))
            desktop.press_key(explorer["handle"], "enter")
            wait_for(lambda: new_window(previous, folder.name))
            print("PASS Explorer launch, focus, navigation and control inspection", flush=True)

            subprocess.Popen(["mspaint.exe"])
            paint = wait_for(lambda: new_window(previous | {explorer["handle"]}, "Paint"))
            owned.append((paint["handle"], "Paint"))
            desktop.window_action(paint["handle"], "focus")
            controls = ControlSession().observe(paint["handle"])["controls"]
            assert controls, "Paint supplied no accessible controls"
            desktop.press_key(paint["handle"], "escape")
            assert desktop.active_window()["handle"] == paint["handle"]
            print("PASS Paint launch, focus, key input and control inspection", flush=True)

            desktop.open_settings("sound")
            settings = wait_for(lambda: new_window(previous | {
                explorer["handle"], paint["handle"]}, "Settings"))
            owned.append((settings["handle"], "Settings"))
            desktop.window_action(settings["handle"], "focus")
            controls = ControlSession().observe(settings["handle"])["controls"]
            assert controls, "Settings supplied no accessible controls"
            print("PASS Settings sound page launch, focus and control inspection", flush=True)
        finally:
            close_owned(owned)


if __name__ == "__main__":
    main()
