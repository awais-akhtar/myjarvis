"""Ask the agent, with planning on, to save web page text to a file, then verify the file independently.

The default cases use a local page, so the result does not depend on the internet. `--network` adds one real
search request, which a search engine may answer with a bot check; that outcome is reported, never bypassed.
"""
import argparse
import http.server
import shutil
import tempfile
import threading
import time
from dataclasses import replace
from pathlib import Path

from jarvis.app.factory import create_agent
from jarvis.config import Settings
from jarvis.tools.actions import HUMAN_CHECK

PAGE = (b"<html><title>Jarvis page</title><body><h1>Heading words</h1>"
        b"<p>Paragraph about owls and ferns.</p></body></html>")
ALLOWED = {"save_page_text", "browse"}
WORDS = ["Heading words", "owls and ferns"]


class Handler(http.server.BaseHTTPRequestHandler):
    def do_GET(self):
        self.send_response(200)
        self.send_header("Content-Length", str(len(PAGE)))
        self.end_headers()
        self.wfile.write(PAGE)

    def log_message(self, *_):
        pass


def run(label, request, settings, folder, expected=None):
    approvals = []

    def approve(name, arguments):
        approvals.append(name)
        return name in ALLOWED

    agent = create_agent(settings, approve)
    started = time.monotonic()
    answer = agent.run(request)
    print(f"INFO {label}: {time.monotonic() - started:.0f}s, approvals {approvals}", flush=True)
    files = sorted(folder.glob("*.txt"))
    if not files and expected is None and "Manual action needed" in answer:
        print(f"PASS {label} stopped for a human check instead of saving the check page", flush=True)
        return ""
    assert files, f"No file was saved. Answer: {answer[:300]}"
    assert not HUMAN_CHECK.search(files[0].read_text(encoding="utf-8")[:2000]), "A human-check page was saved"
    text = files[0].read_text(encoding="utf-8")
    missing = [part for part in expected or [] if part not in text]
    assert not missing, f"The saved text lacks {missing}; it holds {text[:200]!r}"
    print(f"PASS {label} saved {len(text)} characters", flush=True)
    return text


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--network", action="store_true", help="also run one real web search")
    options = parser.parse_args()
    settings = replace(Settings.load(), planning=True)
    runs = settings.data_dir / "live-runs"
    runs.mkdir(parents=True, exist_ok=True)
    server = http.server.ThreadingHTTPServer(("127.0.0.1", 0), Handler)
    threading.Thread(target=server.serve_forever, daemon=True).start()
    url = f"http://127.0.0.1:{server.server_address[1]}/"
    cases = [("direct save request", "Save the text of {url} as {path}", WORDS),
             ("free-form request", "Copy the words on {url} into a notes file called {path}", WORDS)]
    if options.network:
        cases.append(("real web search", "Look up jarvis voice assistant on the web and keep the results in {path}",
                      None))
    failures = []
    for label, template, expected in cases:
        folder = Path(tempfile.mkdtemp(prefix="browser-", dir=runs))
        try:
            path = (folder / "page.txt").relative_to(settings.workspace)
            run(label, template.format(url=url, path=path), settings, folder, expected)
        except Exception as exc:  # noqa: BLE001 - report every case before failing the run
            failures.append(label)
            print(f"FAIL {label}: {exc}", flush=True)
        finally:
            shutil.rmtree(folder, ignore_errors=True)
    server.shutdown()
    if failures:
        raise SystemExit(f"Failed: {'; '.join(failures)}")


if __name__ == "__main__":
    main()
