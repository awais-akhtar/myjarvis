"""Ask the real model, with planning on, to use Notepad and Paint, then verify the saved files independently.

Approval is limited to the desktop tools a user would expect for these requests; anything else is refused.
"""
import shutil
import sys
import tempfile
import time
from dataclasses import dataclass, replace
from pathlib import Path

from PIL import Image
from support import close_owned, forget_notepad_session

from jarvis.app.factory import create_agent
from jarvis.config import Settings
from jarvis.tools import desktop

ALLOWED = {"open_app", "window_action", "control_action", "input_action", "press_key", "save_document",
           "screenshot", "save_page_text", "make_pdf"}


@dataclass(frozen=True)
class Case:
    label: str
    request: str
    filename: str
    window: str  # part of the title of the application window the case opens
    check: object  # callable(path) -> error text or ""


def notepad_holds(path):
    text = path.read_text(encoding="utf-8", errors="replace")
    return "" if "buy more tea" in text else f"The note holds {text[:100]!r}"


def painting_has_ink(path):
    image = Image.open(path).convert("RGB")
    dark = sum(1 for pixel in image.getdata() if sum(pixel) < 150)
    return "" if dark > 50 else f"The picture has only {dark} dark pixels"


def pdf_names_page(path):
    return "" if path.read_bytes()[:4] == b"%PDF" else "Not a PDF"


CASES = (
    Case("Notepad note", "Open Notepad, write 'buy more tea' in it and save it as {name}", "tea.txt", "Notepad",
         notepad_holds),
    Case("Notepad, free-form", "Use Notepad to jot 'buy more tea' and keep it as {name}", "tea2.txt", "Notepad",
         notepad_holds),
    Case("Paint drawing", "Open Paint, draw a square and a triangle and save the picture as {name}", "shapes.png",
         "Paint", painting_has_ink),
    Case("Paint, free-form", "Make me a drawing of a rectangle in Paint and keep it as {name}", "box.png", "Paint",
         painting_has_ink),
)


def run_case(case, settings):
    runs = settings.data_dir / "live-runs"
    runs.mkdir(parents=True, exist_ok=True)
    folder = Path(tempfile.mkdtemp(prefix="apps-", dir=runs))
    target = folder / case.filename
    approvals = []

    def approve(name, arguments):
        approvals.append(name)
        return name in ALLOWED

    agent = create_agent(settings, approve)
    windows = {w["handle"] for w in desktop.list_windows()}
    started = time.monotonic()
    wall_start = time.time()
    try:
        answer = agent.run(case.request.format(name=target.relative_to(settings.workspace)))
        print(f"INFO {case.label}: {time.monotonic() - started:.0f}s, approvals {approvals}", flush=True)
        assert target.exists(), f"The task did not save the file. Answer: {answer[:300]}"
        error = case.check(target)
        assert not error, error
        print(f"PASS {case.label} saved a verified file", flush=True)
    finally:
        close_owned([(w["handle"], case.window) for w in desktop.list_windows()
                     if w["handle"] not in windows and case.window.casefold() in w["title"].casefold()])
        time.sleep(1)
        if case.window == "Notepad":
            forget_notepad_session(wall_start)
        shutil.rmtree(folder, ignore_errors=True)


def main():
    settings = replace(Settings.load(), planning=True)
    failures = []
    wanted = [word.casefold() for word in sys.argv[1:]]  # optional: run only cases whose window name is listed
    for case in CASES:
        if wanted and case.window.casefold() not in wanted:
            continue
        try:
            run_case(case, settings)
        except Exception as exc:  # noqa: BLE001 - report every case before failing the run
            failures.append(case.label)
            print(f"FAIL {case.label}: {exc}", flush=True)
    if failures:
        raise SystemExit(f"Failed: {'; '.join(failures)}")


if __name__ == "__main__":
    main()
