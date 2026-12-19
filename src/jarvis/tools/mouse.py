"""Mouse control by screen position: move, click, double or right click, middle click, and drag.

Positions are absolute pixels ("500,300"), a named place on the screen ("center", "top left") or a step from
where the pointer is now ("left 200"). Absolute pixels outside the screen are refused, and relative steps stop at
the screen edge. pyautogui's corner fail-safe stays on, so moving the pointer into a screen corner aborts a run.
"""
import re

from . import pointer

PLACES = {
    "center": (0.5, 0.5), "middle": (0.5, 0.5), "top": (0.5, 0.05), "bottom": (0.5, 0.95), "left": (0.05, 0.5),
    "right": (0.95, 0.5), "top left": (0.1, 0.1), "top right": (0.9, 0.1), "bottom left": (0.1, 0.9),
    "bottom right": (0.9, 0.9),
}
CLICKS = {"click": ("left", 1), "left click": ("left", 1), "double click": ("left", 2), "double": ("left", 2),
          "right click": ("right", 1), "right": ("right", 1), "middle click": ("middle", 1), "middle": ("middle", 1)}
DEFAULT_STEP = 100
MOVE_SECONDS = 0.35
TOLERANCE = 3
DRAG_STEP_PIXELS = 6  # distance between the moves of a drag; modern apps need many small moves, not one jump
DRAG_STEP_SECONDS = 0.004
MOUSEEVENT_MOVE, MOUSEEVENT_LEFTDOWN, MOUSEEVENT_LEFTUP, MOUSEEVENT_ABSOLUTE = 0x0001, 0x0002, 0x0004, 0x8000


def _gui():
    import pyautogui
    pyautogui.FAILSAFE = True
    return pyautogui


def _send(flags: int, x: int, y: int, screen: tuple[int, int]):
    """One real mouse input event at a screen position; apps see it as the user's own hand."""
    import ctypes
    width, height = screen
    ctypes.windll.user32.mouse_event(flags | MOUSEEVENT_ABSOLUTE,
                                     int(x * 65535 / max(1, width - 1)), int(y * 65535 / max(1, height - 1)), 0, 0)


def drag_path(points: list[tuple[int, int]]):
    """Press the left button at the first point, travel through the others in small steps, then release.

    pyautogui moves the pointer by setting its position, which apps such as Paint do not treat as a drag. Real
    input events do work. The button is always released, and a pointer thrown into a screen corner aborts the run.
    """
    import time

    gui = _gui()
    screen = tuple(gui.size())
    x, y = points[0]
    gui.moveTo(x, y)
    _send(MOUSEEVENT_MOVE, x, y, screen)
    _send(MOUSEEVENT_LEFTDOWN, x, y, screen)
    try:
        for target in points[1:]:
            distance = max(abs(target[0] - x), abs(target[1] - y))
            steps = max(1, distance // DRAG_STEP_PIXELS)
            for step in range(1, steps + 1):
                gui.failSafeCheck()
                _send(MOUSEEVENT_MOVE, round(x + (target[0] - x) * step / steps),
                      round(y + (target[1] - y) * step / steps), screen)
                time.sleep(DRAG_STEP_SECONDS)
            x, y = target
    finally:
        _send(MOUSEEVENT_LEFTUP, x, y, screen)


def _point(gui, text: str) -> tuple[int, int]:
    """The screen position a spoken target names; an empty target means where the pointer is now."""
    width, height = gui.size()
    here = gui.position()
    text = text.strip().lower()
    if not text:
        return here.x, here.y
    if absolute := re.fullmatch(r"(\d{1,5})\s*[, ]\s*(\d{1,5})", text):
        x, y = int(absolute[1]), int(absolute[2])
        if not (0 <= x < width and 0 <= y < height):
            raise ValueError(f"That is off the screen, which is {width} by {height} pixels")
        return x, y
    if text in PLACES:
        return int(width * PLACES[text][0]), int(height * PLACES[text][1])
    if step := re.fullmatch(r"(left|right|up|down)(?: (?:by )?(\d{1,4}))?(?: pixels?)?", text):
        distance = int(step[2] or DEFAULT_STEP)
        dx, dy = {"left": (-distance, 0), "right": (distance, 0), "up": (0, -distance), "down": (0, distance)}[step[1]]
        return max(0, min(width - 1, here.x + dx)), max(0, min(height - 1, here.y + dy))
    raise ValueError("Name a place such as center or top left, pixels such as 500,300, or a step such as left 200")


def mouse(action: str, target: str = "", to: str = ""):
    """Act with the mouse. action: position, move, click, double, right, middle or drag (drag ends at ``to``)."""
    gui = _gui()
    if action == "position":
        here = gui.position()
        return {"x": here.x, "y": here.y, "say": f"The pointer is at {here.x}, {here.y}.", "verified": True}
    if action not in {"move", "click", "double", "right", "middle", "drag"}:
        raise ValueError("Mouse actions are position, move, click, double, right, middle and drag")
    x, y = _point(gui, target)
    end = _point(gui, to) if action == "drag" else (x, y)
    if action == "drag" and not to.strip():
        raise ValueError("Say where to drag to")
    pointer.glide(x, y, ripple=False)
    if action == "drag":
        drag_path([(x, y), end])
    elif action != "move":
        pointer.show_ripple(x, y)
        button, clicks = CLICKS[{"click": "click", "double": "double click", "right": "right click",
                                 "middle": "middle click"}[action]]
        gui.click(button=button, clicks=clicks)
    here = gui.position()
    reached = abs(here.x - end[0]) <= TOLERANCE and abs(here.y - end[1]) <= TOLERANCE
    return {"x": here.x, "y": here.y, "performed": action, "verified": reached,
            "say": f"{action.capitalize()} at {here.x}, {here.y}."}
