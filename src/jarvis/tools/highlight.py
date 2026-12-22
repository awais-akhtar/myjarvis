"""An outline drawn around the control Jarvis is about to use, so what it is looking at and clicking can be seen.

Like the click ripple it runs as its own process with a click-through window that never takes focus, so it can
neither block a click nor change which window is in front. Usage: ``python -m jarvis.tools.highlight L T R B [LABEL]``.
"""
import contextlib
import subprocess
import sys

from .ripple import _click_through, _give_focus_back, _show_without_focus

SECONDS = 0.9
EDGE = 4  # width of the outline, and of the margin kept for it
MIN_SIDE = 6
MAX_SIDE_SHARE = 0.9  # an outline over nearly the whole screen says nothing, so it is not drawn
COLOUR = "#00e5ff"
LABEL_CHARS = 40


def box(left: int, top: int, right: int, bottom: int, screen: tuple[int, int]):
    """The outline's (x, y, width, height) with a margin, kept on the screen; None when it would say nothing."""
    width, height = right - left, bottom - top
    if width < MIN_SIDE or height < MIN_SIDE:
        return None
    if width > screen[0] * MAX_SIDE_SHARE and height > screen[1] * MAX_SIDE_SHARE:
        return None
    x, y = max(0, left - EDGE), max(0, top - EDGE)
    return x, y, min(screen[0], right + EDGE) - x, min(screen[1], bottom + EDGE) - y


def caption(label: str) -> str:
    return " ".join(str(label).split())[:LABEL_CHARS]


def show_box(left: int, top: int, right: int, bottom: int, label: str = ""):
    """Start the outline process and carry on; it removes itself after about a second."""
    entry = ["--highlight"] if getattr(sys, "frozen", False) else ["-m", "jarvis.tools.highlight"]
    with contextlib.suppress(OSError):
        subprocess.Popen([sys.executable, *entry, *map(str, (int(left), int(top), int(right), int(bottom))),
                          caption(label)],
                         creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0),
                         stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)


def show(left: int, top: int, right: int, bottom: int, label: str = ""):
    import ctypes
    import tkinter
    user32 = ctypes.windll.user32
    placed = box(left, top, right, bottom, (user32.GetSystemMetrics(0), user32.GetSystemMetrics(1)))
    if placed is None:
        return
    x, y, width, height = placed
    user32.GetForegroundWindow.restype = ctypes.c_void_p
    previous = user32.GetForegroundWindow()
    window = tkinter.Tk()
    window.withdraw()
    _give_focus_back(previous)
    window.overrideredirect(True)
    window.attributes("-topmost", True)
    window.attributes("-disabled", True)
    window.configure(background="black")
    window.attributes("-transparentcolor", "black")
    window.geometry(f"{width}x{height}+{x}+{y}")
    canvas = tkinter.Canvas(window, width=width, height=height, background="black", highlightthickness=0)
    canvas.pack()
    canvas.create_rectangle(EDGE // 2, EDGE // 2, width - EDGE // 2, height - EDGE // 2, outline=COLOUR, width=EDGE)
    if label := caption(label):
        canvas.create_text(EDGE * 2, EDGE * 2, text=label, anchor="nw", fill=COLOUR, font=("Segoe UI", 9, "bold"))
    window.update_idletasks()
    window.title("Jarvis highlight")
    _show_without_focus(_click_through(window))
    _give_focus_back(previous)
    window.after(int(SECONDS * 1000), window.destroy)
    window.mainloop()


if __name__ == "__main__":
    show(*map(int, sys.argv[1:5]), *sys.argv[5:6])
