"""Entry point for the portable Windows bundle."""
import importlib
import multiprocessing
import os
import queue
import sys
import tempfile
import traceback
from pathlib import Path

from jarvis.app.desktop_app import main

# Imported only when a command first needs them, so the bundle check loads each one.
LAZY_MODULES = ("comtypes.client", "comtypes.stream", "llama_cpp", "playwright.sync_api", "psutil", "pyautogui",
                "pycaw.pycaw", "pythoncom", "pywinauto", "sounddevice", "vosk", "win32com.client",
                "jarvis.tools.labels", "jarvis.tools.ripple", "jarvis.tools.highlight")


def prepare_process():
    """A windowed exe has no output streams, and libraries that print would crash without them."""
    for name in ("stdout", "stderr"):
        if getattr(sys, name) is None:
            setattr(sys, name, open(os.devnull, "w", encoding="utf-8"))  # noqa: SIM115 - lives as long as we do
    if getattr(sys, "frozen", False) and os.getenv("LOCALAPPDATA"):
        # Playwright otherwise looks for its browsers inside the bundle, where none are installed.
        os.environ.setdefault("PLAYWRIGHT_BROWSERS_PATH", str(Path(os.environ["LOCALAPPDATA"]) / "ms-playwright"))


def self_check(models=False):
    from jarvis.app.orb_render import render_frames
    from jarvis.app.tray import Tray
    from jarvis.storage.store import Store

    for module in LAZY_MODULES:
        importlib.import_module(module)
    assert next(render_frames(64))
    assert Tray(queue.Queue()).icon.menu
    with tempfile.TemporaryDirectory() as directory:
        from jarvis.tools.pdf import compose, load_pdf
        sample = Path(directory) / "check.pdf"
        compose("Jarvis PDF check", sample)
        assert "Jarvis PDF check" in load_pdf(sample).pages[0].extract_text()
        store = Store(Path(directory))
        store.remember("bundle check")
        assert store.memories() == ["bundle check"]
    if models:
        from faster_whisper.vad import get_vad_model

        from jarvis.models.vision import VisionModel
        from jarvis.voice.recognition import _whisper_model

        get_vad_model()
        _whisper_model()
        vision = VisionModel()
        try:
            vision.start()
        finally:
            vision.close()


if __name__ == "__main__":
    multiprocessing.freeze_support()
    prepare_process()
    if sys.argv[1:2] == ["--labels"]:
        from jarvis.tools.labels import show
        show(int(sys.argv[2]), [tuple(map(int, spot.split(","))) for spot in sys.argv[3:]])
    elif sys.argv[1:2] == ["--ripple"]:
        from jarvis.tools.ripple import show
        show(int(sys.argv[2]), int(sys.argv[3]))
    elif sys.argv[1:2] == ["--highlight"]:
        from jarvis.tools.highlight import show
        show(*map(int, sys.argv[2:6]), *sys.argv[6:7])
    elif "--self-check" in sys.argv[1:]:
        try:
            self_check("--models" in sys.argv)
        except Exception:  # the exit code is the answer; a windowed crash dialog would stall the installer check
            traceback.print_exc()
            sys.exit(1)
    else:
        main()
