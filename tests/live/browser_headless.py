"""Verify browser interaction against a temporary local page without visible UI."""
import threading
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from tempfile import TemporaryDirectory

from playwright.sync_api import sync_playwright

from jarvis.tools.browser import BrowserRuntime
from jarvis.tools.watchers import WatchBoard
from jarvis.util.waiting import wait_until


class Fixture(BaseHTTPRequestHandler):
    def do_GET(self):
        if self.path == "/sample":
            self.send_response(200)
            self.send_header("Content-Disposition", "attachment; filename=sample.txt")
            self.send_header("Content-Type", "application/octet-stream")
            self.send_header("Content-Length", "4102")
            self.end_headers()
            self.wfile.write(b"x" * 4096)
            self.wfile.flush()
            self.server.release.wait(12)
            self.wfile.write(b"world!")
            return
        body = b"""<!doctype html><title>Jarvis browser fixture</title>
        <label>Search <input id="query"></label>
        <button id="find" onclick="document.querySelector('#result').textContent =
        'Found: ' + document.querySelector('#query').value">Find</button>
        <p id="result"></p>"""
        self.send_response(200)
        self.send_header("Content-Type", "text/html; charset=utf-8")
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)

    def log_message(self, *_):
        pass


def check_download(server, folder, channel):
    server.release = threading.Event()
    notices = []
    board = WatchBoard(notify=lambda text, title: notices.append(text), downloads=folder)
    with sync_playwright() as pw:
        browser = pw.chromium.launch_persistent_context(str(folder / "profile"), channel=channel, headless=True)
        try:
            page = browser.new_page()
            session = browser.new_cdp_session(page)
            session.send("Browser.setDownloadBehavior", {"behavior": "allow", "downloadPath": str(folder)})
            page.goto(f"http://127.0.0.1:{server.server_port}/")
            page.evaluate("""() => {
                const a = document.createElement('a');
                a.href = '/sample'; a.download = 'sample.txt'; a.click();
            }""")
            wait_until(lambda: list(folder.glob("*.crdownload")), timeout=7)
            board.watch_download()
            server.release.set()
            wait_until(lambda: notices, timeout=10)
            assert "completed file" in notices[0], notices
            assert (folder / "sample.txt").read_bytes() == b"x" * 4096 + b"world!"
            print(f"PASS {channel} download watch and independent byte check")
        finally:
            server.release.set()
            board.stop_watching()
            browser.close()


def main():
    server = ThreadingHTTPServer(("127.0.0.1", 0), Fixture)
    thread = threading.Thread(target=server.serve_forever, daemon=True)
    thread.start()
    try:
        with TemporaryDirectory() as directory:
            result = BrowserRuntime(Path(directory)).run(
                f"http://127.0.0.1:{server.server_port}/", approved=True, actions=[
                    {"action": "fill", "selector": "#query", "value": "quarterly report"},
                    {"action": "expect_value", "selector": "#query", "value": "quarterly report"},
                    {"action": "click", "role": "button", "name": "Find"},
                    {"action": "expect_text", "selector": "#result", "text": "Found: quarterly report"},
                    {"action": "expect_visible", "selector": "#result"}])
            evidence = result["browser"]["evidence"]
            assert sum(bool(step.get("verified")) for step in evidence) == 4
            assert Path(result["artifact"]).is_file()
            print("PASS headless browser fill, click and result verification")
            for channel in ("chrome", "msedge"):
                folder = Path(directory) / channel
                folder.mkdir()
                check_download(server, folder, channel)
    finally:
        server.shutdown()
        server.server_close()
        thread.join(timeout=2)


if __name__ == "__main__":
    main()
