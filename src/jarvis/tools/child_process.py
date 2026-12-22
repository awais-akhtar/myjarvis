"""Runs a Windows program and waits for it without trapping the person who asked.

``subprocess.run`` with a long timeout holds the whole request for that long, and saying "stop" cannot reach it. This
waits in short slices instead: when the person stops Jarvis, or the time runs out, the program is ended and the call
gives up at once. ``cancelled`` is set by the app to the stop flag; it is a plain hook so nothing here knows the agent.
"""
import os
import subprocess
import time

NO_WINDOW = getattr(subprocess, "CREATE_NO_WINDOW", 0)
SLICE = 0.1  # seconds between looks at the stop flag


def system32(program: str) -> str:
    """The full path of a Windows program, so a look-alike earlier on the path is never run instead."""
    return os.path.join(os.environ.get("SYSTEMROOT", r"C:\Windows"), "System32", program)


class Cancelled(subprocess.SubprocessError):
    """The person said stop while the program was still running."""


cancelled = lambda: False  # noqa: E731 - replaced by the app with the stop flag's ``is_set``


def powershell(script: str, seconds: float = 12, text: str = "", strict: bool = False) -> str:
    """What a PowerShell script prints; the one place Jarvis starts PowerShell.

    A failing script gives nothing, or with ``strict`` raises ``RuntimeError``. Text from the user never goes inside
    the script: it arrives as ``$env:JARVIS_TEXT``.
    """
    done = run(["powershell.exe", "-NoProfile", "-NonInteractive", "-Command", script], seconds,
               env={**os.environ, "JARVIS_TEXT": text}, encoding="utf-8")
    if strict and done.returncode:
        raise RuntimeError(done.stderr.strip()[:300] or "The command failed")
    return done.stdout.strip()


def run(argv: list[str], seconds: float = 12, clock=time.monotonic, env=None,
        encoding=None) -> subprocess.CompletedProcess:
    """Like ``subprocess.run`` with captured text output; raises ``TimeoutExpired`` or ``Cancelled`` after ending it."""
    child = subprocess.Popen(argv, stdout=subprocess.PIPE, stderr=subprocess.PIPE, text=True, errors="replace",
                             encoding=encoding, env=env,
                             creationflags=NO_WINDOW)  # noqa: S603 - argv is built by this program, never by a shell
    deadline = clock() + seconds
    try:
        while True:
            try:
                out, err = child.communicate(timeout=SLICE)
                return subprocess.CompletedProcess(argv, child.returncode, out, err)
            except subprocess.TimeoutExpired:
                if cancelled():
                    raise Cancelled(f"stopped while running {argv[0]}") from None
                if clock() >= deadline:
                    raise subprocess.TimeoutExpired(argv, seconds) from None
    except BaseException:
        child.kill()
        child.communicate()
        raise
