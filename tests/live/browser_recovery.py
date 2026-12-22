"""Exercise two installed browsers against a disposable local origin. Run on an idle Windows desktop."""
import tempfile
import threading
import time
from concurrent.futures import ThreadPoolExecutor
from http.server import BaseHTTPRequestHandler, HTTPServer
from pathlib import Path

from playwright.sync_api import sync_playwright

from jarvis.app.factory import create_agent
from jarvis.config import Settings
from jarvis.tools import desktop, focus

# What the machine-level check reads on the way to the page; none of it changes anything.
READS = {"dns_check", "gateway_check", "proxy_state", "app_crashes", "wifi_link", "radio", "recent_errors"}


class Origin(BaseHTTPRequestHandler):
    def do_GET(self):
        edge = "Edg/" in self.headers.get("User-Agent", "")
        if edge == self.server.edge and self.headers.get("Cache-Control") != "no-cache":
            self.close_connection = True
            return
        self.send_response(200)
        self.send_header("Content-Type", "text/html")
        self.end_headers()
        self.wfile.write(b"<title>Recovery</title><h1>Verified Jarvis local recovery</h1>")


def exercise(server, folder, handle):
    app = "Edge" if server.edge else "Chrome"
    settings = Settings(provider="qwen", model="qwen3-vl-2b", base_url="", workspace=folder, data_dir=folder,
                        planning=True)
    agent = create_agent(settings, lambda *_: False)
    execute = agent.execute
    keys = []

    def guarded(call, **kwargs):
        if call.name == "press_key" and call.arguments["handle"] == handle:
            keys.append(call.arguments["key"])
        elif call.name not in {"list_windows", *READS}:
            raise InterruptedError("Unexpected tool outside disposable browser")
        return execute(call, **kwargs)

    server.server_activate()  # the page comes back as soon as it is reloaded, as after a repaired connection
    server.thread = threading.Thread(target=server.serve_forever, daemon=True)
    server.thread.start()

    agent.execute = guarded
    try:
        print(agent.run(f"My internet is working, but {app} isn't opening websites. Fix it."))
        case = agent.store.problem()
        print(case["history"])
        assert case["solved"] and keys == ["f5", "ctrl+f5"]
        assert any("Second browser loaded" in line for line in case["history"])
    finally:
        if agent.model._qwen:
            agent.model._qwen.close()


def run(channel):
    before = {w["handle"] for w in desktop.list_windows()}
    origin = HTTPServer(("127.0.0.1", 0), Origin, bind_and_activate=False)
    with origin as server, tempfile.TemporaryDirectory() as folder:
        server.edge = channel == "msedge"
        server.server_bind()
        url = f"http://127.0.0.1:{server.server_port}/"
        with sync_playwright() as pw, ThreadPoolExecutor(1) as worker:
            browser = pw.chromium.launch(channel=channel, headless=False, args=["--force-renderer-accessibility"])
            try:
                page = browser.new_page()
                try:
                    page.goto(url, timeout=5000)
                except Exception as exc:
                    assert "ERR_CONNECTION_REFUSED" in str(exc), str(exc)
                time.sleep(1)
                handle, = [w["handle"] for w in desktop.list_windows()
                           if w["handle"] not in before and w["title"].startswith("127.0.0.1 -")]
                focus.bring_to_front(handle)
                worker.submit(exercise, server, Path(folder), handle).result()
                page.wait_for_function("document.title === 'Recovery'", timeout=5000)
                assert page.url == url
                assert page.locator("h1").inner_text() == "Verified Jarvis local recovery"
            finally:
                browser.close()
                if getattr(server, "thread", None):
                    server.shutdown()


if __name__ == "__main__":
    for channel in ("chrome", "msedge"):
        run(channel)
