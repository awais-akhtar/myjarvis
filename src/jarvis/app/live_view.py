"""On-demand desktop views. Tk owns the windows and releases the DWM thumbnail on close."""
import ctypes as ct
import tkinter as tk
from ctypes import wintypes as win

from ..tools import desktop
from ..tools.base import Tool


class Thumbnail(ct.Structure):
    _fields_ = [("flags", win.DWORD), ("destination", win.RECT), ("source", win.RECT),
                ("opacity", win.BYTE), ("visible", win.BOOL), ("client_only", win.BOOL)]


def fit(width, height, source_width, source_height):
    ratio = min(width / source_width, height / source_height)
    w, h = max(1, int(source_width * ratio)), max(1, int(source_height * ratio))
    x, y = (width - w) // 2, (height - h) // 2
    return x, y, x + w, y + h


def hex_color(rgb):
    return "#{:02X}{:02X}{:02X}".format(*rgb[:3])


class LiveView:
    def __init__(self, app):
        self.app = app
        self.window = self.thumb = self.timer = self.source = None
        self.mode = ""
        self.frozen = False
        self.color = ""
        app.agent.tools["live_view"] = Tool(
            "Desktop view. Mirror the foreground application, magnify the pointer, freeze or resume the lens, "
            "sample a color, or dismiss the view.", self.request, {"mode": "string"}, ("mode",))

    def request(self, mode):
        """Only direct user commands may start a view. Wait for Tk to confirm the result."""
        from ..agent.commands import match_command

        call = match_command(self.app.agent.request)
        if not call or call.name != "live_view" or call.arguments.get("mode") != mode:
            raise ValueError("Ask for the desktop view directly")
        return self._on_main(mode)

    def _on_main(self, mode):
        import queue

        result = queue.Queue(maxsize=1)

        def run():
            try:
                if self.app.agent.stop.event.is_set():
                    raise InterruptedError
                result.put(self.change(mode))
            except Exception as exc:
                result.put(exc)

        self.app.root.after(0, run)
        answer = result.get(timeout=8)
        if isinstance(answer, Exception):
            raise answer
        return {"verified": True, "say": answer}

    def close(self):
        if self.timer:
            self.app.root.after_cancel(self.timer)
        if self.thumb:
            ct.windll.dwmapi.DwmUnregisterThumbnail(self.thumb)
        if self.window:
            self.window.destroy()
        if getattr(self, "canvas", None) is not None:
            self.canvas.image = None
        self.canvas = None
        self.window = self.timer = self.thumb = self.source = None
        self.mode, self.frozen, self.color = "", False, ""

    def change(self, mode):
        if mode == "dismiss":
            self.close()
            return "Desktop view closed."
        if mode in {"freeze", "resume"}:
            if self.mode != "lens":
                raise ValueError("Say magnify my cursor first")
            if mode == "freeze" and not self.color:
                raise ValueError("Move the pointer outside the lens first")
            self.frozen = mode == "freeze"
            self.window.title("Frozen  ·  " + self.color if self.frozen else "Jarvis lens")
            return "Lens frozen." if self.frozen else "Lens following the pointer."
        if mode == "color":
            if not self.color:
                raise ValueError("Say magnify my cursor first")
            return self.color
        if mode not in {"mirror", "lens"}:
            raise ValueError("Unknown desktop view")
        self.close()
        try:
            self.mode = mode
            if mode == "mirror":
                self.source = desktop.target_window()
                if self.app.agent.extras.memory.excluded(self.source["title"]):
                    raise ValueError("That window is excluded from preview")
            view = self.window = tk.Toplevel(self.app.root)
            view.configure(bg="#080e19")
            view.attributes("-topmost", True)
            view.geometry("420x252+30+60")
            view.minsize(220, 140)
            view.protocol("WM_DELETE_WINDOW", self.close)
            view.bind("<Escape>", lambda _: self.close())
            view.update_idletasks()
            if mode == "mirror":
                import win32gui

                view.title("Jarvis  ·  Live window")
                thumb = win.HANDLE()
                target = win32gui.GetParent(view.winfo_id()) or view.winfo_id()
                if ct.windll.dwmapi.DwmRegisterThumbnail(win.HWND(target), win.HWND(self.source["handle"]),
                                                       ct.byref(thumb)):
                    raise RuntimeError("Windows could not mirror this application")
                self.thumb = thumb
                self._resize()
                view.bind("<Configure>", self._resize)
            else:
                view.title("Jarvis lens")
                self.canvas = tk.Canvas(view, bg="#080e19", highlightthickness=0)
                self.canvas.pack(fill="both", expand=True)
                self.canvas.bind("<Button-1>", lambda _: self.change("resume" if self.frozen else "freeze"))
                view.update_idletasks()
            self._tick()
        except Exception:
            self.close()
            raise
        return "Live window pinned." if mode == "mirror" else "Lens active. Click it to freeze."

    def _resize(self, event=None):
        if not self.thumb:
            return
        size = win.SIZE()
        dwm = ct.windll.dwmapi
        if dwm.DwmQueryThumbnailSourceSize(self.thumb, ct.byref(size)) or min(size.cx, size.cy) <= 0:
            self.close()
            raise RuntimeError("Window preview unavailable")
        w = self.window
        rect = fit(w.winfo_width(), w.winfo_height(), size.cx, size.cy)
        props = Thumbnail(flags=9, destination=win.RECT(*rect), visible=True)
        if dwm.DwmUpdateThumbnailProperties(self.thumb, ct.byref(props)):
            self.close()
            raise RuntimeError("Windows rejected the preview")

    @staticmethod
    def _position():
        point = win.POINT()
        if not ct.windll.user32.GetPhysicalCursorPos(ct.byref(point)):
            raise OSError("Cannot locate the pointer")
        return point.x, point.y

    def _sample(self, radius):
        from PIL import ImageGrab

        x, y = self._position()
        return ImageGrab.grab((x-radius, y-radius, x+radius+1, y+radius+1), all_screens=True)

    def _tick(self):
        self.timer = None
        if self.app.agent.stop.event.is_set():
            self.close()
            return
        try:
            if self.source:
                import win32gui

                handle = self.source["handle"]
                if not win32gui.IsWindow(handle) or win32gui.GetWindowText(handle) != self.source["title"]:
                    self.close()
                    return
            elif not self.frozen:
                self._draw_lens()
        except Exception:
            self.close()
            raise
        self.timer = self.app.root.after(250 if self.source else 100, self._tick)

    def _draw_lens(self):
        from PIL import ImageTk

        canvas = self.canvas
        w, h = canvas.winfo_width(), canvas.winfo_height()
        if 0 <= canvas.winfo_pointerx() - canvas.winfo_rootx() < w and (
                0 <= canvas.winfo_pointery() - canvas.winfo_rooty() < h):
            return
        image = self._sample(48)
        self.color = hex_color(image.getpixel((48, 48)))
        edge = min(1600, max(w, h))
        canvas.image = ImageTk.PhotoImage(image.resize((edge, edge), 0))
        canvas.delete("all")
        x, y = w // 2, h // 2
        canvas.create_image(x, y, image=canvas.image)
        canvas.create_oval(x-7, y-7, x+7, y+7, outline="black", width=4)
        canvas.create_oval(x-7, y-7, x+7, y+7, outline="white", width=2)
        canvas.create_rectangle(8, h-36, 125, h-8, fill="#101827", outline="")
        canvas.create_rectangle(15, h-29, 30, h-15, fill=self.color, outline="white")
        canvas.create_text(76, h-22, text=self.color, fill="white", font=("Consolas", -16))
