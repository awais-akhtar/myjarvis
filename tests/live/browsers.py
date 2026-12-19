"""Drive real Edge and Chrome windows through UI Automation against a local test page.

Each browser starts with a throwaway profile, so the user's own browser sessions are never touched.
The page reports submissions to this process, which is the evidence of success.
"""
import http.server
import os
import shutil
import subprocess
import tempfile
import threading
from pathlib import Path
from urllib.parse import parse_qs, urlsplit
from uuid import uuid4

from support import close_owned, new_window, stop_processes_using, wait_for

from jarvis.tools import desktop
from jarvis.tools.control_session import ControlSession

BROWSERS = {
    "Edge": r"C:\Program Files (x86)\Microsoft\Edge\Application\msedge.exe",
    "Chrome": r"C:\Program Files\Google\Chrome\Application\chrome.exe",
}
PAGE = """<!doctype html><title>{title}</title>
<label>Search <input id="q" aria-label="Search"></label>
<button onclick="fetch('/submit?q='+encodeURIComponent(document.getElementById('q').value))
 .then(()=>document.getElementById('r').textContent='Submitted')">Find</button>
<p id="r">Waiting</p>"""


def serve(title, submissions):
    class Handler(http.server.BaseHTTPRequestHandler):
        def do_GET(self):
            parts = urlsplit(self.path)
            if parts.path == "/submit":
                submissions.extend(parse_qs(parts.query).get("q", []))
                body = b"ok"
            else:
                body = PAGE.format(title=title).encode()
            self.send_response(200)
            self.send_header("Content-Length", str(len(body)))
            self.end_headers()
            self.wfile.write(body)

        def log_message(self, *_):
            pass

    server = http.server.ThreadingHTTPServer(("127.0.0.1", 0), Handler)
    threading.Thread(target=server.serve_forever, daemon=True).start()
    return server


def find_control(session, handle, name, timeout=20):
    """Wait for a named control; browsers expose page content to UI Automation only after a client asks."""
    return wait_for(lambda: next((c for c in session.observe(handle, name)["controls"]
                                  if c["name"].casefold() == name.casefold()), None),
                    timeout, f"{name!r} control never appeared in the browser's accessibility tree")


def check_browser(label, executable):
    if not Path(executable).is_file():
        print(f"SKIP {label}: not installed", flush=True)
        return
    title = f"Jarvis browser test {uuid4().hex[:8]}"
    submissions = []
    server = serve(title, submissions)
    previous = {w["handle"] for w in desktop.list_windows()}
    profile = tempfile.mkdtemp(prefix="jarvis-browser-")
    owned = []
    subprocess.Popen([executable, f"--user-data-dir={profile}", "--no-first-run",
                                "--no-default-browser-check", "--new-window",
                                f"http://127.0.0.1:{server.server_address[1]}/"])
    try:
        window = wait_for(lambda: new_window(previous, title), 40, f"{label} window did not appear")
        owned.append((window["handle"], title))
        desktop.window_action(window["handle"], "focus")
        session = ControlSession()
        find_control(session, window["handle"], "Search")
        session.act_named(window["handle"], "Search", "set_text", "jarvis browser")
        session.act_named(window["handle"], "Find", "invoke")
        wait_for(lambda: submissions == ["jarvis browser"], 10, f"page received {submissions!r}")
        print(f"PASS {label} launch, focus, accessible page controls, text entry and button", flush=True)
    finally:
        close_owned(owned)
        server.shutdown()
        stop_processes_using(profile)
        shutil.rmtree(profile, ignore_errors=True)


def main():
    if os.name != "nt":
        raise SystemExit("Interactive Windows is required")
    failures = []
    for label, executable in BROWSERS.items():
        try:
            check_browser(label, executable)
        except Exception as exc:  # noqa: BLE001 - report every browser before failing the run
            failures.append(label)
            print(f"FAIL {label}: {exc}", flush=True)
    if failures:
        raise SystemExit(f"Failed: {', '.join(failures)}")


if __name__ == "__main__":
    main()
