"""Numbered labels drawn over the screen for a short while. Clicks pass through them and they never take focus."""
import sys

from .ripple import _click_through, _give_focus_back, _show_without_focus

CLEAR = "#010203"  # this colour is shown as fully transparent


def show(seconds: int, spots: list[tuple[int, int]]):
    import ctypes
    import tkinter
    ctypes.windll.user32.GetForegroundWindow.restype = ctypes.c_void_p
    previous = ctypes.windll.user32.GetForegroundWindow()
    window = tkinter.Tk()
    window.withdraw()
    window.title("Jarvis click ripple")  # the same title as the ripple, so it is never taken for a working window
    window.overrideredirect(True)
    window.attributes("-topmost", True)
    window.attributes("-transparentcolor", CLEAR)
    width, height = window.winfo_screenwidth(), window.winfo_screenheight()
    window.geometry(f"{width}x{height}+0+0")
    canvas = tkinter.Canvas(window, bg=CLEAR, highlightthickness=0)
    canvas.pack(fill="both", expand=True)
    for number, (x, y) in enumerate(spots, 1):
        half = 6 + 4 * len(str(number))
        canvas.create_rectangle(x - half, y - 10, x + half, y + 10, fill="#facc15", outline="#111827")
        canvas.create_text(x, y, text=str(number), fill="#111827", font=("Segoe UI", 10, "bold"))
    window.update_idletasks()
    _show_without_focus(_click_through(window))
    _give_focus_back(previous)
    window.after(seconds * 1000, window.destroy)
    window.mainloop()


if __name__ == "__main__":
    show(int(sys.argv[1]), [tuple(map(int, spot.split(","))) for spot in sys.argv[2:]])
