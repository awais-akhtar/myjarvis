"""Verify browser interaction against a temporary local page without visible UI."""
import threading
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from tempfile import TemporaryDirectory

from jarvis.tools.browser import BrowserRuntime


class Fixture(BaseHTTPRequestHandler):
    def do_GET(self):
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
    finally:
        server.shutdown()
        server.server_close()
        thread.join(timeout=2)


if __name__ == "__main__":
    main()
