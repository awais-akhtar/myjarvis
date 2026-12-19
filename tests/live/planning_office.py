"""Ask the real model, with planning on, to write and save a Word note, then verify the file independently.

Approval is limited to the desktop tools a user would expect for this request. Anything else is refused, which
makes an off-task action visible as a failure instead of a side effect.
"""
import shutil
import tempfile
import time
from dataclasses import dataclass, replace
from pathlib import Path

from office_apps import APPS, OFFICE, TEXT, OfficeApp, process_ids, saved_text, stop_new_processes
from support import close_owned

from jarvis.app.factory import create_agent
from jarvis.config import Settings
from jarvis.tools import desktop

ALLOWED = {"open_app", "window_action", "control_action", "input_action", "press_key", "save_document",
           "screenshot"}


@dataclass(frozen=True)
class Case:
    label: str
    request: str
    app: OfficeApp
    extension: str
    part: str
    expected: tuple


WORD, EXCEL, POWERPOINT = APPS
CASES = (
    Case("Word, rule-split request",
         "Open Word, type the sentence '{text}' into the new document, then save it as {path}",
         WORD, ".docx", "word/document.xml", (TEXT,)),
    Case("Word, free-form request", "Make me a Word document that says '{text}' and keep a copy as {path}",
         WORD, ".docx", "word/document.xml", (TEXT,)),
    Case("Excel, free-form request",
         "Put the values 'Alpha, Beta, Gamma' in a new Excel workbook and keep it as {path}",
         EXCEL, ".xlsx", "xl/sharedStrings.xml", ("Alpha", "Beta", "Gamma")),
    Case("PowerPoint, free-form request",
         "Create a PowerPoint slide titled 'Quarterly review' and keep it as {path}",
         POWERPOINT, ".pptx", "ppt/slides/slide1.xml", ("Quarterly review",)),
)


def run_case(case, settings):
    runs = settings.data_dir / "live-runs"
    runs.mkdir(parents=True, exist_ok=True)
    folder = Path(tempfile.mkdtemp(prefix="planning-", dir=runs))
    target = folder / f"output{case.extension}"
    approvals = []

    def approve(name, arguments):
        approvals.append((name, {k: v for k, v in arguments.items() if k != "text"}))
        return name in ALLOWED

    agent = create_agent(settings, approve)
    process, windows = case.app.process, {w["handle"] for w in desktop.list_windows()}
    processes = process_ids(process)
    request = case.request.format(text=TEXT, path=target.relative_to(settings.workspace))
    started = time.monotonic()
    try:
        answer = agent.run(request)
        used = [name for name, _ in approvals]
        print(f"INFO {case.label}: {time.monotonic() - started:.0f}s, approvals {used}", flush=True)
        assert target.exists(), f"The task did not save the file. Answer: {answer[:300]}"
        text = saved_text(target, case.part)
        missing = [part for part in case.expected if part not in text]
        assert not missing, f"The saved file lacks {missing}; it holds {text[:200]!r}"
        print(f"PASS {case.label} saved a verified file under planning", flush=True)
    finally:
        close_owned([(w["handle"], case.app.name) for w in desktop.list_windows()
                     if w["handle"] not in windows and case.app.name in w["title"]])
        stop_new_processes(process, processes)
        time.sleep(1)
        shutil.rmtree(folder, ignore_errors=True)


def main():
    if not (OFFICE / "WINWORD.EXE").is_file():
        raise SystemExit("SKIP Office is not installed")
    settings = replace(Settings.load(), planning=True)
    failures = []
    for case in CASES:
        try:
            run_case(case, settings)
        except Exception as exc:  # noqa: BLE001 - report every case before failing the run
            failures.append(case.label)
            print(f"FAIL {case.label}: {exc}", flush=True)
    if failures:
        raise SystemExit(f"Failed: {'; '.join(failures)}")


if __name__ == "__main__":
    main()
