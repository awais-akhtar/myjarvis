"""Run spoken-style commands through the agent against real windows and real files, without any model.

Opens its own Notepad and Calculator. Every command that targets "the window in front" is refused unless that
window is one this check opened, so a focus change by the user stops the check instead of typing elsewhere.
"""
import ctypes
import os
import subprocess
import tempfile
import threading
import time
from functools import partial
from http.server import SimpleHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from uuid import uuid4

from support import close_owned, new_window, wait_for

from jarvis.agent.loop import Agent
from jarvis.agent.stop import Stop
from jarvis.storage.store import Store
from jarvis.tools import desktop
from jarvis.tools.registry import build


class NoModel:
    def complete(self, *_args, **_kwargs):
        raise AssertionError("This command should have been handled without the model")


def check(label, condition, detail=""):
    if not condition:
        raise SystemExit(f"FAIL {label} {detail}")
    print(f"PASS {label}", flush=True)


def clipboard(value=None):
    """Read the text clipboard, or replace it, through PowerShell."""
    command = "Get-Clipboard -Raw" if value is None else "Set-Clipboard -Value $env:CLIP_TEXT"
    done = subprocess.run(["powershell.exe", "-NoProfile", "-Command", command], capture_output=True, text=True,
                          env={**os.environ, "CLIP_TEXT": value or ""}, timeout=30, check=False)
    return done.stdout.rstrip("\r\n")


def brightness_level():
    return int(clipboard_free_powershell("(Get-CimInstance -Namespace root/WMI -ClassName WmiMonitorBrightness)"
                                         ".CurrentBrightness").splitlines()[0])


def clipboard_free_powershell(script):
    done = subprocess.run(["powershell.exe", "-NoProfile", "-Command", script], capture_output=True, text=True,
                          timeout=30, check=True)
    return done.stdout.strip()


def volume_level():
    from pycaw.pycaw import AudioUtilities
    return round(AudioUtilities.GetSpeakers().EndpointVolume.GetMasterVolumeLevelScalar() * 100)


def main():
    with tempfile.TemporaryDirectory() as temp:
        root = Path(temp).resolve()
        stop = Stop()
        tools = build(root, data_dir=root / ".data", stop=stop)
        agent = Agent(NoModel(), tools, Store(root / ".data"), stop, lambda *_: True, planning=True)

        def say(request):
            answer = agent.run(request)
            check(f"{request!r}", "incomplete" not in answer.lower() and "error" not in answer.lower(), answer)

        say("create a folder called invoices")
        say("write a note called todo.txt saying buy milk")
        say("copy todo.txt to invoices")
        check("copy is on disk", (root / "invoices/todo.txt").read_text() == "buy milk")
        say("rename todo.txt to shopping.txt")
        check("rename is on disk", (root / "shopping.txt").is_file() and not (root / "todo.txt").exists())
        say("make a pdf hello.pdf saying 'Hello from Jarvis'")
        say("convert shopping.txt to pdf")
        (root / "page.html").write_text("<h1>Local page</h1>", encoding="utf-8")
        handler = partial(SimpleHTTPRequestHandler, directory=str(root))
        with ThreadingHTTPServer(("127.0.0.1", 0), handler) as server:
            threading.Thread(target=server.serve_forever, daemon=True).start()
            say(f"save http://127.0.0.1:{server.server_address[1]}/page.html as page.pdf")
            server.shutdown()
        for name in ("hello.pdf", "shopping.pdf", "page.pdf"):
            check(f"{name} is a real PDF", (root / name).read_bytes().startswith(b"%PDF-"))

        for topic in ("what's my computer name", "how much free space is on my c drive", "is there battery left",
                      "what's my ip address", "what's running right now", "what's my uptime", "which wifi am i on"):
            print("INFO", topic, "->", agent.run(topic).replace("\n", " | ")[:140], flush=True)
        check("calculator", agent.run("what is 15 percent of 240") == "15 percent of 240 = 36")
        check("calculator words", agent.run("calculate 12 times 5 plus 3").endswith("= 63"))
        check("conversion", agent.run("convert 5 km to miles") == "5 km is 3.10686 miles")
        check("days until", "days until" in agent.run("how many days until christmas"))
        kept = clipboard()
        try:
            say("copy 'jarvis clipboard test' to my clipboard")
            check("clipboard set and read back", agent.run("what's on my clipboard") == "jarvis clipboard test")
            say("clear the clipboard")
            check("clipboard cleared", clipboard() == "")
        finally:
            clipboard(kept)
        try:
            before = brightness_level()
        except Exception as exc:  # noqa: BLE001 - a desktop display has no brightness control
            print("SKIP brightness:", str(exc)[:100], flush=True)
        else:
            try:
                say("turn the brightness down")
                lowered = brightness_level()
                check("brightness went down", lowered < before or before == 0, f"{before} -> {lowered}")
            finally:
                agent.tools["brightness"].function("set", before)
            check("brightness restored", abs(brightness_level() - before) <= 2)
        seen = {w["handle"] for w in desktop.list_windows()}
        say("open downloads")
        explorer = wait_for(lambda: new_window(seen, "Downloads"))
        close_owned([(explorer["handle"], "Downloads")])
        check("Downloads opened in Explorer", True)
        say("add to my notes: ring the dentist")
        say("jot down: buy milk")
        notes = (root / "notes.md").read_text(encoding="utf-8")
        check("both notes were saved with a timestamp", "ring the dentist" in notes and "buy milk" in notes)
        check("notes are read back", "buy milk" in agent.run("read my notes"))
        say("take a screenshot")
        shots = list((root / "screenshots").glob("*.png"))
        check("screenshot is a PNG", len(shots) == 1 and shots[0].read_bytes()[:4] == b"\x89PNG")

        owned = []
        real_target = tools["target_window"].function

        def guarded_target():
            target = real_target()
            if target["handle"] not in {handle for handle, _ in owned}:
                raise RuntimeError(f"Window in front is not owned by this check: {target['title']!r}")
            return target

        object.__setattr__(tools["target_window"], "function", guarded_target)
        previous = {w["handle"] for w in desktop.list_windows()}
        note = root / f"Jarvis-{uuid4().hex[:8]}.txt"
        note.write_text("", encoding="utf-8")

        def front(handle):
            desktop.window_action(handle, "focus")
            time.sleep(0.8)

        def saved_as(expected):
            say("press ctrl+s")
            wait_for(lambda: note.read_text(encoding="utf-8-sig") == expected, timeout=8)
            check(f"Notepad file contains {expected!r}", True)

        try:
            subprocess.Popen(["notepad.exe", str(note)])
            notepad = wait_for(lambda: new_window(previous, note.stem))["handle"]
            owned.append((notepad, note.stem))
            front(notepad)
            say("Jarvis, can you please type hello from jarvis")
            saved_as("hello from jarvis")
            say("select all")
            say("type replaced by voice")
            saved_as("replaced by voice")
            kept = clipboard()  # copy and paste use the real clipboard, which is restored afterwards
            try:
                say("select all")
                say("copy")
                say("press right")
                say("paste")
                saved_as("replaced by voicereplaced by voice")
                say("undo")
                saved_as("replaced by voice")
                check("copy reached the clipboard", clipboard() == "replaced by voice")
            finally:
                clipboard(kept)
            say("maximize this window")
            check("Windows reports it maximized", ctypes.windll.user32.IsZoomed(notepad))
            say("minimize this window")
            check("Windows reports it minimized", ctypes.windll.user32.IsIconic(notepad))
            front(notepad)
            close_owned([owned.pop()])  # Windows 11 Notepad opens a second file as a tab of the same window

            long = root / f"Jarvis-long-{uuid4().hex[:8]}.txt"
            long.write_text("\n".join(f"line {n}" for n in range(300)), encoding="utf-8")
            subprocess.Popen(["notepad.exe", str(long)])
            scrolled = wait_for(lambda: new_window(previous, long.stem))["handle"]
            owned.append((scrolled, long.stem))
            front(scrolled)
            say("scroll down")
            say("type X")
            say("save it")
            wait_for(lambda: "X" in long.read_text(encoding="utf-8-sig"), timeout=8)
            close_owned([owned.pop()])
            check("scrolling moved the cursor away from the top",
                  not long.read_text(encoding="utf-8-sig").startswith("X"))

            (root / "list.txt").write_text("opened by voice", encoding="utf-8")
            say("open list.txt")
            opened = wait_for(lambda: new_window(previous, "list"))
            owned.append((opened["handle"], "list"))
            check("open list.txt shows a window", True)

            before = volume_level()
            say("turn the volume down")
            time.sleep(0.5)
            lowered = volume_level()
            say("turn the volume up")
            time.sleep(0.5)
            check("volume went down then back up", lowered < before and volume_level() >= before - 1,
                  f"{before} -> {lowered} -> {volume_level()}")

            subprocess.Popen(["calc.exe"])
            calculator = wait_for(lambda: new_window(previous, "Calculator"))["handle"]
            owned.append((calculator, "Calculator"))
            front(calculator)
            for button in ("Clear", "Seven", "Plus", "Five", "Equals"):
                say(f"click {button}")
            controls = agent.tools["inspect_window"].function(calculator)["controls"]
            check("Calculator shows 12", any("12" in c["name"] for c in controls))
        finally:
            close_owned(owned)


if __name__ == "__main__":
    main()
