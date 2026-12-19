"""Test Jarvis against newly created Notepad and Calculator windows."""
import os
import subprocess
import tempfile
import time
from pathlib import Path
from uuid import uuid4

from support import close_owned, wait_for

from jarvis.agent.stop import Stop
from jarvis.tools import desktop
from jarvis.tools.control_session import ControlSession
from jarvis.tools.registry import build


def main():
    if os.name != "nt":
        raise SystemExit("Interactive Windows is required.")
    previous = {w["handle"] for w in desktop.list_windows()}
    owned = []
    root = Path(__file__).resolve().parents[2] / ".jarvis"
    root.mkdir(exist_ok=True)
    stop = Stop()
    assert stop.start_hotkey(), "Ctrl+S stop shortcut could not be registered"
    press_key = build(root, stop=stop)["press_key"].function
    with tempfile.TemporaryDirectory(dir=root) as temp:
        path = Path(temp) / f"Jarvis-{uuid4().hex[:8]}.txt"
        path.write_text("", encoding="utf-8")
        try:
            subprocess.Popen(["notepad.exe", str(path)])
            notepad = wait_for(lambda: next((w["handle"] for w in desktop.list_windows()
                if path.stem in w["title"] and w["handle"] not in previous), None))
            owned.append((notepad, path.stem))
            desktop.window_action(notepad, "focus")
            wait_for(lambda: desktop.active_window()["handle"] == notepad)
            time.sleep(1)
            desktop.press_key(notepad, "ctrl+a")
            expected = "Jarvis native application test — café, 你好, 🌟"
            desktop.input_action(notepad, "type", text=expected)
            press_key(notepad, "ctrl+s")
            wait_for(lambda: path.read_text(encoding="utf-8-sig") == expected, timeout=8)
            print("PASS Notepad launch, focus, typing, save and file verification", flush=True)
            assert not stop.event.is_set(), "Jarvis stop shortcut captured its own Save command"
            print("PASS registered Ctrl+S stop shortcut released for Jarvis Save", flush=True)

            subprocess.Popen(["calc.exe"])
            calculator = wait_for(lambda: next((w["handle"] for w in desktop.list_windows()
                if w["title"].casefold() == "calculator" and w["handle"] not in previous), None))
            owned.append((calculator, "Calculator"))
            desktop.window_action(calculator, "focus")
            wait_for(lambda: desktop.active_window()["handle"] == calculator)
            session = ControlSession()
            names = {c["name"] for c in session.observe(calculator)["controls"]}
            sequence = [("Clear", "Seven", "Plus", "Five", "Equals"),
                        ("Clear", "7", "Add", "5", "Equals")]
            buttons = next((seq for seq in sequence if set(seq).issubset(names)), None)
            if not buttons:
                raise RuntimeError("Calculator button labels are unavailable on this Windows locale.")
            for name in buttons:
                session.act_named(calculator, name, "invoke")
            wait_for(lambda: any("12" in c["name"] for c in session.observe(calculator)["controls"]))
            print("PASS Calculator control invocation and result verification", flush=True)
        finally:
            close_owned(owned)


if __name__ == "__main__":
    main()
