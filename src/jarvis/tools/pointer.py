"""A visible pointer: the real mouse glides to where Jarvis acts and a ripple marks the click.

The glide and ripple are only for the person watching. They never decide whether an action succeeded, and a
failure to draw them is ignored. pyautogui's corner fail-safe is left to propagate so a person can still abort by
throwing the pointer into a screen corner.
"""
import contextlib
import random
import subprocess
import sys
import time

MIN_SECONDS = 0.3
MAX_SECONDS = 1.1
PIXELS_PER_SECOND = 1500
STEP_SECONDS = 0.01
CURVE = 0.12  # how far the path bows away from a straight line, as a share of its length


def path(start: tuple, end: tuple, steps: int, bend: float) -> list[tuple[int, int]]:
    """A hand-like route: a gentle curve, slow to leave, quick in the middle and slow to arrive."""
    (x0, y0), (x1, y1) = start, end
    middle_x, middle_y = (x0 + x1) / 2 - (y1 - y0) * bend, (y0 + y1) / 2 + (x1 - x0) * bend
    points = []
    for step in range(1, steps + 1):
        t = step / steps
        t = t * t * t * (t * (t * 6 - 15) + 10)  # ease in and out
        points.append((round((1 - t) ** 2 * x0 + 2 * (1 - t) * t * middle_x + t * t * x1),
                       round((1 - t) ** 2 * y0 + 2 * (1 - t) * t * middle_y + t * t * y1)))
    return points


def glide(x: int, y: int, ripple: bool = True):
    """Move the pointer to ``x, y`` the way a hand would, then show a ripple there."""
    import pyautogui
    pyautogui.FAILSAFE = True
    here = pyautogui.position()
    seconds = max(MIN_SECONDS, min(MAX_SECONDS, ((here.x - x) ** 2 + (here.y - y) ** 2) ** 0.5 / PIXELS_PER_SECOND))
    width, height = pyautogui.size()
    for px, py in path((here.x, here.y), (x, y), max(2, int(seconds / STEP_SECONDS)), random.uniform(-CURVE, CURVE)):
        # Kept off the screen's edge, so the curve itself can never trip the corner fail-safe.
        inside = (min(max(px, 1), width - 2), min(max(py, 1), height - 2)) if (px, py) != (x, y) else (x, y)
        pyautogui.moveTo(*inside, _pause=False)
        time.sleep(STEP_SECONDS)
    if ripple:
        show_ripple(x, y)


def show_ripple(x: int, y: int):
    """Start the ripple process and carry on; it removes itself after about half a second."""
    # The packaged program has no separate interpreter, so it is started again with a switch of its own.
    entry = ["--ripple"] if getattr(sys, "frozen", False) else ["-m", "jarvis.tools.ripple"]
    with contextlib.suppress(OSError):
        subprocess.Popen([sys.executable, *entry, str(int(x)), str(int(y))],
                         creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0),
                         stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
