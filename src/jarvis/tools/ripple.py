"""A short click ripple drawn on screen, run as its own process so it never touches the app's own windows.

Usage: ``python -m jarvis.tools.ripple X Y``. The window is click-through and never takes focus.
"""
import sys

SIZE = 120
FRAMES = 12
FRAME_MS = 35
GA_ROOT, GWL_EXSTYLE, SW_SHOWNOACTIVATE = 2, -20, 4
LAYERED, TRANSPARENT, TOOLWINDOW, NOACTIVATE = 0x80000, 0x20, 0x80, 0x08000000  # click-through and never activated
COLOUR_STEPS = ("#00e5ff", "#00c8e6", "#00a9c7", "#0088a3", "#00677c", "#004555")  # bright to faint on black


def _click_through(window):
    import ctypes
    user32 = ctypes.windll.user32
    user32.GetAncestor.restype = ctypes.c_void_p
    hwnd = user32.GetAncestor(window.winfo_id(), GA_ROOT)  # the top-level window, not Tk's inner frame
    style = user32.GetWindowLongPtrW(hwnd, GWL_EXSTYLE)
    user32.SetWindowLongPtrW(hwnd, GWL_EXSTYLE, style | LAYERED | TRANSPARENT | TOOLWINDOW | NOACTIVATE)
    return hwnd


def _show_without_focus(hwnd):
    import ctypes
    ctypes.windll.user32.ShowWindow(ctypes.c_void_p(hwnd), SW_SHOWNOACTIVATE)


def _give_focus_back(previous):
    """Return the foreground to ``previous``; a new process's first window is given the focus, whatever its style."""
    import ctypes
    user32 = ctypes.windll.user32
    if previous and user32.GetForegroundWindow() != previous:
        user32.SetForegroundWindow(ctypes.c_void_p(previous))


def show(x: int, y: int):
    import ctypes
    import tkinter
    ctypes.windll.user32.GetForegroundWindow.restype = ctypes.c_void_p
    previous = ctypes.windll.user32.GetForegroundWindow()
    window = tkinter.Tk()
    window.withdraw()  # stay hidden until the never-activate style is set
    _give_focus_back(previous)
    window.overrideredirect(True)
    window.attributes("-topmost", True)
    window.attributes("-disabled", True)  # a disabled window cannot be activated, so it can never take focus
    window.configure(background="black")
    window.attributes("-transparentcolor", "black")
    window.geometry(f"{SIZE}x{SIZE}+{x - SIZE // 2}+{y - SIZE // 2}")
    canvas = tkinter.Canvas(window, width=SIZE, height=SIZE, background="black", highlightthickness=0)
    canvas.pack()
    window.update_idletasks()
    window.title("Jarvis click ripple")
    _show_without_focus(_click_through(window))
    _give_focus_back(previous)
    middle = SIZE // 2

    def frame(index=0):
        canvas.delete("all")
        if index >= FRAMES:
            window.destroy()
            return
        radius = 6 + index * (middle - 8) / FRAMES
        colour = COLOUR_STEPS[min(len(COLOUR_STEPS) - 1, index * len(COLOUR_STEPS) // FRAMES)]
        canvas.create_oval(middle - radius, middle - radius, middle + radius, middle + radius, outline=colour, width=3)
        canvas.create_oval(middle - 4, middle - 4, middle + 4, middle + 4, fill=colour, outline=colour)
        window.after(FRAME_MS, frame, index + 1)

    frame()
    window.mainloop()


if __name__ == "__main__":
    show(int(sys.argv[1]), int(sys.argv[2]))
