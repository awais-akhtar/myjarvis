"""Entry point for the portable Windows bundle."""
import queue
import sys
import tempfile
from pathlib import Path

from jarvis.app.desktop_app import main


def self_check(models=False):
    from jarvis.app.tray import Tray
    from jarvis.app.voice_orb import render_frames
    from jarvis.storage.store import Store

    assert next(render_frames(64))
    assert Tray(queue.Queue()).icon.menu
    with tempfile.TemporaryDirectory() as directory:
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
    if sys.argv[1:2] == ["--labels"]:
        from jarvis.tools.labels import show
        show(int(sys.argv[2]), [tuple(map(int, spot.split(","))) for spot in sys.argv[3:]])
    elif "--self-check" in sys.argv[1:]:
        self_check("--models" in sys.argv)
    else:
        main()
