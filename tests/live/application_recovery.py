"""Check real Windows app recovery with empty windows and a private Jarvis store."""
import multiprocessing
import subprocess
import tempfile
import time
import tkinter as tk
from functools import partial
from pathlib import Path
from uuid import uuid4

import win32con
import win32gui
from support import close_owned, new_window, wait_for

from jarvis.agent.repair import repair
from jarvis.app.factory import create_agent
from jarvis.config import Settings
from jarvis.tools import desktop, screens
from jarvis.tools.skills_system import application_health


def draft_window(title, ready, resume, show_dialog, finish):
    root = tk.Tk()
    root.title(title)
    draft = tk.Entry(root)
    draft.insert(0, "unsaved lighthouse notes")
    draft.pack()
    root.update()
    ready.set()
    resume.wait(18)
    deadline = time.monotonic() + 35
    dialog = None
    while not finish.is_set() and time.monotonic() < deadline:
        if show_dialog.is_set() and dialog is None:
            dialog = tk.Toplevel(root)
            dialog.title("Confirm unsaved draft")
            dialog.transient(root)
            tk.Label(dialog, text="Disposable test draft").pack()
            root.attributes("-disabled", True)
        root.update()
        time.sleep(0.02)
    assert draft.get() == "unsaved lighthouse notes"
    root.destroy()


def stalled_window(agent, owned):
    """Stall a separate application's message pump until Windows and Jarvis both detect the stall."""
    title = "Draft" + uuid4().hex[:10]
    ready, resume, show_dialog, finish = (multiprocessing.Event() for _ in range(4))
    process = multiprocessing.Process(target=draft_window, args=(title, ready, resume, show_dialog, finish))
    process.start()
    history = []

    def observe(line):
        history.append(line)
        if "Initial application state: hung" in line:
            resume.set()

    try:
        assert ready.wait(12)
        handle = win32gui.FindWindow(None, title)
        owned.append((handle, title))
        try:
            wait_for(lambda: application_health(title)["status"] == "hung", timeout=12)
            verified, report = repair(agent, "hung:" + title, observe)
            assert verified and any("state: hung" in line for line in history), (report, history)
            show_dialog.set()
            dialog = wait_for(lambda: application_health(title).get("modal"), timeout=5)
            verified, report = repair(agent, "fault:" + title, observe)
            assert not verified and "dialog" in report.lower() and win32gui.IsWindowVisible(dialog), report
            print("PASS modal dialog preserved without dismissing the unsaved draft")
        finally:
            owned.pop()
    finally:
        resume.set()
        finish.set()
        process.join(5)
        if process.is_alive():
            process.terminate()
            process.join(5)
    assert process.exitcode == 0
    print("PASS detected a real message-pump stall and verified recovery with the draft intact")


def main():
    with tempfile.TemporaryDirectory() as folder:
        settings = Settings(provider="qwen", model="qwen3-vl-2b", base_url="", workspace=Path(folder),
                            data_dir=Path(folder), planning=True)
        agent = create_agent(settings, lambda *_: False)
        owned = []
        execute = agent.execute

        def guarded(call, **kwargs):
            reads = {"application_health", "list_windows", "active_window", "understand_screen", "target_window"}
            reads.update({"top_programs", "app_crashes"})
            if call.name not in reads:
                args = call.arguments
                if call.name not in {"window_action", "move_window_to_screen"} or not owned or (
                        args.get("handle") != owned[-1][0] or args.get("action") == "close"):
                    raise InterruptedError("Operation outside the owned window")
            return execute(call, **kwargs)

        agent.execute = guarded
        try:
            stalled_window(agent, owned)
            for exe, name, title in (("charmap.exe", "charmap", "Character Map"), ("mspaint.exe", "Paint", "Paint"),
                                     ("winver.exe", "winver", "About Windows")):
                if application_health(name)["status"] != "absent":
                    print("Skipped existing app", name)
                    continue
                before = {w["handle"] for w in desktop.list_windows()}
                subprocess.Popen([exe])
                window = wait_for(partial(new_window, before, title), timeout=10)
                handle = window["handle"]
                owned.append((handle, title))
                assert application_health(name).get("handle") == handle
                if name == "charmap":
                    report = agent.run("charmap is slow")
                    print(report)
                    assert "MB" in report and "responds" in report, report
                    assert not agent.store.problem()["solved"]
                    agent.store.save_problem(None)
                win32gui.ShowWindow(handle, 6)
                assert win32gui.IsIconic(handle)
                print(agent.run(f"Fix {name} disappeared"))
                assert screens.reachable(handle) and win32gui.GetForegroundWindow() == handle
                assert agent.store.problem()["solved"]
                print(agent.run(f"Fix {name} is not working"))
                assert not agent.store.problem()["solved"]
                agent.run("forget my case")
                if name == "charmap":
                    time.sleep(.5)
                    dc = win32gui.GetWindowDC(handle)
                    try:
                        left, top, right, bottom = win32gui.GetWindowRect(handle)
                        win32gui.FillRect(dc, (0, 0, right - left, bottom - top),
                                          win32gui.GetStockObject(win32con.WHITE_BRUSH))
                    finally:
                        win32gui.ReleaseDC(handle, dc)
                    print(agent.run("Fix this app"))
                    print(agent.store.problem()["history"])
                    assert agent.store.problem()["solved"]
                win32gui.ShowWindow(handle, 9)
                rect = win32gui.GetWindowRect(handle)
                try:
                    win32gui.SetWindowPos(handle, 0, -5000, -4000, 0, 0, 5)
                    assert not screens.reachable(handle)
                    print(agent.run(f"Fix {name} is off screen"))
                    assert screens.reachable(handle)
                finally:
                    win32gui.SetWindowPos(handle, 0, *rect[:2], 0, 0, 5)
            print(agent.run("show repair statistics"))
            assert owned
        finally:
            close_owned(owned)
            if agent.model._qwen:
                agent.model._qwen.close()


if __name__ == "__main__":
    main()
