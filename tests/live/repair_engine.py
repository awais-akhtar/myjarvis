"""Check the repair engine on the real machine: read-only first, then one real repair of a load this check creates.

Part one only reads: nothing is closed, restarted or deleted, because every other change is refused. Part two starts
eight copies of cmd.exe under the name repair_burner.exe, each spinning one core, so the machine really is slow, and
lets Jarvis find and close exactly those. Nothing else is allowed to close. The copies are always ended at the end.
"""
import shutil
import subprocess
import tempfile
import time
from pathlib import Path

import psutil

from jarvis.app.factory import create_agent
from jarvis.config import Settings
from jarvis.tools.child_process import NO_WINDOW

BURNER = "repair_burner"
COPIES = 8
READS = {"dns_check", "gateway_check", "proxy_state", "app_crashes", "system_load", "top_programs", "startup_apps",
         "temp_preview", "wifi_link", "application_health", "recent_errors", "microphone_state", "self_check",
         "hardware_health", "radio", "list_windows", "active_window", "disk_report"}


def guarded(agent, allow_burner):
    execute = agent.execute

    def check(call, **kwargs):
        if call.name == "radio" and call.arguments.get("state"):
            raise InterruptedError("The live check never switches a radio")
        if call.name == "close_program":
            if not (allow_burner and call.arguments.get("name") == BURNER):
                raise InterruptedError(f"The live check will not close {call.arguments.get('name')}")
        elif call.name not in READS:
            raise InterruptedError(f"The live check will not run {call.name}")
        return execute(call, **kwargs)
    agent.execute = check


def start_load(burner: Path) -> list[int]:
    """Start the spinning copies from a PowerShell that then exits, so they are not Jarvis's own children (it never
    closes those). Returns their process ids; only these are ever ended by this check."""
    script = (f"1..{COPIES} | ForEach-Object {{ (Start-Process -FilePath '{burner}' -WindowStyle Hidden -PassThru "
              "-ArgumentList '/c','for /l %i in (0,0,1) do @rem').Id }")
    done = subprocess.run(["powershell", "-NoProfile", "-Command", script], capture_output=True, text=True, timeout=60,
                          creationflags=NO_WINDOW)
    return [int(line) for line in done.stdout.split() if line.isdigit()]


def end_load(ids: list[int]):
    for pid in ids:
        try:
            process = psutil.Process(pid)
            if process.name().lower() == f"{BURNER}.exe":  # never a reused id that now belongs to something else
                process.kill()
                process.wait(10)
        except psutil.Error:
            pass


def main():
    with tempfile.TemporaryDirectory() as folder:
        settings = Settings(provider="qwen", model="qwen3-vl-2b", base_url="", workspace=Path(folder),
                            data_dir=Path(folder), planning=True)
        allowed = {"close_program": False}
        agent = create_agent(settings, lambda name, args=None: bool(
            allowed.get(name) and (args or {}).get("name") == BURNER))
        guarded(agent, allow_burner=True)
        print("== read only ==")
        for said in ("fix my internet is not working", "fix my computer is slow", "fix my disk is full",
                     "fix my microphone isn't working", "fix chrome is slow", "check hardware health",
                     "show repair history"):
            try:
                print(f"> {said}\n{agent.run(said)}\n", flush=True)
            except InterruptedError as stopped:
                print(f"> {said}\nNOT RUN: {stopped}\n", flush=True)
        print("== a real load ==")
        burner = Path(folder) / f"{BURNER}.exe"
        shutil.copy(Path(r"C:\Windows\System32\cmd.exe"), burner)
        children = start_load(burner)
        allowed["close_program"] = True
        try:
            time.sleep(3)
            print(agent.run("fix my computer is slow"))
            time.sleep(1)
            alive = [pid for pid in children if psutil.pid_exists(pid)
                     and psutil.Process(pid).name().lower() == f"{BURNER}.exe"]
            print("burners still running:", len(alive))
            assert not alive, "Jarvis did not close the load that was making the computer slow"
            assert any(row[5] for row in agent.store.repair_history("slow_pc")), "the fix was not recorded as working"
            print(agent.run("show repair history"))
        finally:
            end_load(children)  # the copy's file stays locked until the process is really gone
    print("repair engine live check passed")


if __name__ == "__main__":
    main()
