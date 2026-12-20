"""Notes where the window was stuck whenever it stops responding, so an intermittent freeze can be explained.

The window ticks on its own thread; a second thread checks the ticks and, when they stop for long enough,
writes what the window's thread was executing at that moment.
"""
import sys
import threading
import time
import traceback
from datetime import datetime

LIMIT = 2.0  # seconds without a tick that count as a freeze
TICK_MS = 250
MAX_BYTES = 200_000


def watch(root, path, limit: float = LIMIT, clock=time.monotonic) -> threading.Event:
    """Start watching ``root`` from its own thread; set the returned event to stop."""
    window_thread = threading.get_ident()
    last = [clock()]
    stop = threading.Event()

    def tick():
        last[0] = clock()
        if not stop.is_set():
            root.after(TICK_MS, tick)

    def check():
        reported = None
        while not stop.wait(limit / 4):
            since = last[0]
            if clock() - since > limit and reported != since:
                reported = since  # one note for each freeze
                frame = sys._current_frames().get(window_thread)
                if frame is not None:
                    _write(path, clock() - since, "".join(traceback.format_stack(frame)))

    tick()
    threading.Thread(target=check, daemon=True).start()
    return stop


def _write(path, seconds: float, stack: str):
    try:
        if path.exists() and path.stat().st_size > MAX_BYTES:
            path.unlink()
        path.parent.mkdir(parents=True, exist_ok=True)
        with path.open("a", encoding="utf-8") as log:
            log.write(f"{datetime.now():%Y-%m-%d %H:%M:%S} window unresponsive for {seconds:.1f} s at:\n{stack}\n")
    except OSError:
        pass  # a diagnostic must never add to the trouble
