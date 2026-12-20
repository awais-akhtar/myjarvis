"""Picture and accessibility skills: window shots, clipboard shots, colours, image files, wallpaper, magnifier.

Nothing here overwrites or deletes a file. New files go to Pictures/Jarvis.
"""
import ctypes
import io
import os
import re
import shutil
import subprocess
import time
from datetime import datetime
from pathlib import Path

from .base import Tool

IMAGE_TYPES = {".png", ".jpg", ".jpeg", ".webp", ".bmp", ".gif"}
FORMATS = {"jpg": ("JPEG", ".jpg"), "jpeg": ("JPEG", ".jpg"), "png": ("PNG", ".png"), "webp": ("WEBP", ".webp")}
MAX_SIDE, MAX_PAGES = 10000, 50
ACCESS_TOOLS = {"magnifier": ("magnify.exe", "Magnifier"), "keyboard": ("osk.exe", "On-screen keyboard")}
# "newest picture", "this image", "my last photo": no particular name, so the most recent one is meant.
NEWEST = re.compile(r"(?:(?:the|my|this|that) )?(?:(?:newest|latest|last|most recent) )?"
                    r"(?:image|picture|photo|one)|(?:the |my )?(?:newest|latest|last)|this|that|it", re.I)
# Plain colour names by a representative value; the nearest one is spoken.
COLOURS = {
    "black": (0, 0, 0), "white": (255, 255, 255), "grey": (128, 128, 128), "light grey": (200, 200, 200),
    "dark grey": (64, 64, 64), "red": (220, 20, 30), "dark red": (128, 0, 0), "orange": (255, 140, 0),
    "brown": (140, 80, 30), "beige": (235, 220, 180), "yellow": (250, 230, 30), "olive": (128, 128, 0),
    "green": (30, 170, 60), "light green": (150, 230, 150), "dark green": (0, 90, 30), "teal": (0, 128, 128),
    "cyan": (0, 220, 230), "light blue": (160, 205, 245), "blue": (20, 100, 220), "dark blue": (10, 30, 110),
    "purple": (130, 40, 170), "pink": (250, 130, 180), "magenta": (230, 20, 200),
}


def colour_name(rgb) -> str:
    """The closest plain name, weighting the channels roughly as the eye does."""
    return min(COLOURS, key=lambda n: sum(w * (a - b) ** 2 for w, a, b in zip((2, 4, 3), rgb, COLOURS[n],
                                                                              strict=True)))


def _window_capture():
    """The window the user is working in, as an image."""
    from . import desktop, reading
    handle = desktop.target_window().get("handle", 0)
    if not handle:
        raise ValueError("I cannot tell which window you mean. Click it first.")
    return reading._capture(handle)[0]


def _screen_capture():
    from PIL import ImageGrab
    return ImageGrab.grab(all_screens=True)


def _pointer():
    """Pointer position and the colour there."""
    import pyautogui  # importing it makes the process DPI aware, so positions match pixels
    from PIL import ImageGrab
    x, y = pyautogui.position()
    pixel = ImageGrab.grab(bbox=(x, y, x + 1, y + 1), all_screens=True).convert("RGB").getpixel((0, 0))
    return (x, y), pixel


def _clipboard_image(image) -> bool:
    """Put a picture on the Windows clipboard as a device independent bitmap."""
    from ctypes import wintypes
    buffer = io.BytesIO()
    image.convert("RGB").save(buffer, "BMP")
    data = buffer.getvalue()[14:]  # the clipboard wants the bitmap without its file header
    user32, kernel32 = ctypes.WinDLL("user32"), ctypes.WinDLL("kernel32")
    kernel32.GlobalAlloc.restype = kernel32.GlobalLock.restype = ctypes.c_void_p
    kernel32.GlobalAlloc.argtypes = [wintypes.UINT, ctypes.c_size_t]
    kernel32.GlobalLock.argtypes = kernel32.GlobalUnlock.argtypes = kernel32.GlobalFree.argtypes = [ctypes.c_void_p]
    user32.OpenClipboard.argtypes = [wintypes.HWND]
    user32.SetClipboardData.argtypes = [wintypes.UINT, ctypes.c_void_p]
    user32.SetClipboardData.restype = ctypes.c_void_p
    memory = kernel32.GlobalAlloc(0x0002, len(data))  # GMEM_MOVEABLE
    if not memory:
        raise RuntimeError("Windows had no memory for the picture")
    ctypes.memmove(kernel32.GlobalLock(memory), data, len(data))
    kernel32.GlobalUnlock(memory)
    for _ in range(10):  # another program may hold the clipboard for a moment
        if user32.OpenClipboard(None):
            break
        time.sleep(0.05)
    else:
        kernel32.GlobalFree(memory)
        raise RuntimeError("Another program is using the clipboard")
    try:
        user32.EmptyClipboard()
        if not user32.SetClipboardData(8, memory):  # CF_DIB; on success Windows owns the memory
            kernel32.GlobalFree(memory)
            return False
    finally:
        user32.CloseClipboard()
    return bool(user32.IsClipboardFormatAvailable(8))


class Wallpaper:
    """Read and change the desktop picture."""

    def get(self) -> str:
        buffer = ctypes.create_unicode_buffer(1024)
        ctypes.windll.user32.SystemParametersInfoW(0x0073, len(buffer), buffer, 0)
        return buffer.value

    def set(self, path: str):
        if not ctypes.windll.user32.SystemParametersInfoW(0x0014, 0, path, 0x01 | 0x02):
            raise RuntimeError("Windows did not accept that wallpaper")


class Launcher:
    """Start and stop the two Windows accessibility tools."""

    def open(self, exe: str):
        os.startfile(exe)

    def running(self, exe: str) -> bool:
        done = subprocess.run(["tasklist.exe", "/FI", f"IMAGENAME eq {exe}", "/NH"], capture_output=True,
                              text=True, timeout=15, check=False,
                              creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0))
        return exe.lower() in done.stdout.lower()

    def close(self, exe: str):
        # Both tools run with extra privileges that refuse to be killed, so they are asked to close as a user would.
        if exe == "magnify.exe":
            import pyautogui
            pyautogui.hotkey("win", "esc")
            return
        user32 = ctypes.windll.user32
        window = user32.FindWindowW("OSKMainClass", None)
        if window:
            user32.PostMessageW(window, 0x0112, 0xF060, 0)  # WM_SYSCOMMAND, SC_CLOSE


class MediaSkills:
    ACTIONS = ("window_screenshot", "screenshot_to_clipboard", "pointer_colour", "convert_image",
               "images_to_pdf", "set_wallpaper", "accessibility_tool", "image_info")

    def __init__(self, pictures: Path | None = None, downloads: Path | None = None, *, window_capture=None,
                 capture=None, pointer=None, clipboard_image=None, wallpaper=None, launcher=None, settle=1.0):
        self.pictures = Path(pictures or Path.home() / "Pictures")
        self.downloads = Path(downloads or Path.home() / "Downloads")
        self.window_capture = window_capture or _window_capture
        self.capture = capture or _screen_capture
        self.pointer = pointer or _pointer
        self.clipboard_image = clipboard_image or _clipboard_image
        self.wallpaper = wallpaper or Wallpaper()
        self.launcher = launcher or Launcher()
        self.settle = settle
        self._previous_wallpaper = ""

    # Files

    def _images(self) -> list[Path]:
        """Pictures and Downloads with one level of subfolders, newest first."""
        found = []
        for root in (self.pictures, self.downloads):
            if root.is_dir():
                for pattern in ("*", "*/*"):
                    found += [p for p in root.glob(pattern) if p.suffix.lower() in IMAGE_TYPES and p.is_file()]
        return sorted(found, key=lambda p: p.stat().st_mtime, reverse=True)

    def _find(self, name: str = "") -> Path:
        name = name.strip().strip("'\"")
        found = self._images()
        if not name or NEWEST.fullmatch(name):
            if not found:
                raise ValueError("There is no picture in Pictures or Downloads")
            return found[0]
        wanted = name.casefold()
        for matches in (lambda p: p.name.casefold() == wanted, lambda p: p.stem.casefold() == wanted,
                        lambda p: wanted in p.name.casefold()):
            hits = [p for p in found if matches(p)]
            if len(hits) > 1:  # Jarvis's own copies never make the person's original ambiguous
                hits = [p for p in hits if p.parent != self.pictures / "Jarvis"] or hits
            if len(hits) == 1:
                return hits[0]
            if hits:
                raise ValueError(f"{len(hits)} pictures match {name!r}: "
                                 + ", ".join(p.name for p in hits[:4]) + ". Say the full file name.")
        raise ValueError(f"I found no picture called {name!r} in Pictures or Downloads")

    def _new_file(self, stem: str, suffix: str) -> Path:
        """A path in Pictures/Jarvis that does not exist yet."""
        folder = self.pictures / "Jarvis"
        folder.mkdir(parents=True, exist_ok=True)
        target, number = folder / f"{stem}{suffix}", 2
        while target.exists():
            target, number = folder / f"{stem}-{number}{suffix}", number + 1
        return target

    def _save(self, image, stem: str, suffix: str, kind: str, **options) -> Path:
        target = self._new_file(stem, suffix)
        buffer = io.BytesIO()
        image.save(buffer, kind, **options)
        with target.open("xb") as stream:
            stream.write(buffer.getvalue())
        return target

    @staticmethod
    def _open(path: Path):
        """The picture upright, fully read, so the file is closed again."""
        from PIL import Image, ImageOps
        with Image.open(path) as image:
            return ImageOps.exif_transpose(image)

    @staticmethod
    def _flat(image):
        """RGB with see-through parts turned white, for formats without transparency."""
        from PIL import Image
        rgba = image.convert("RGBA")
        sheet = Image.new("RGB", rgba.size, "white")
        sheet.paste(rgba, mask=rgba.getchannel("A"))
        return sheet

    # Skills

    def window_screenshot(self):
        """Save only the window in front to Pictures/Jarvis."""
        target = self._save(self.window_capture(), f"window-{datetime.now():%Y%m%d-%H%M%S}", ".png", "PNG")
        return {"say": f"Saved the window as {target.name} in Pictures, Jarvis.", "verified": target.is_file()}

    def screenshot_to_clipboard(self):
        """Copy a picture of the screens to the clipboard."""
        done = self.clipboard_image(self.capture())
        return {"say": "The screenshot is on the clipboard. Press Control V to paste it." if done
                else "Windows did not take the picture onto the clipboard.", "verified": bool(done)}

    def pointer_colour(self):
        """The colour under the mouse pointer."""
        _, rgb = self.pointer()
        code = "#{:02X}{:02X}{:02X}".format(*rgb[:3])
        return {"say": f"That is {colour_name(rgb[:3])}, {code}.", "verified": True}

    def image_info(self, name: str = ""):
        """Dimensions, format and file size of a picture."""
        from PIL import Image
        path = self._find(name)
        width, height = self._open(path).size
        with Image.open(path) as image:
            kind = image.format
        size = path.stat().st_size
        shown = f"{size / 1_048_576:.1f} MB" if size >= 1_048_576 else f"{max(1, round(size / 1024))} KB"
        return {"say": f"{path.name} is {width} by {height} pixels, {kind}, {shown}.", "verified": True}

    def convert_image(self, name: str = "", format: str = "", width: int = 0, percent: int = 0):
        """Resize or convert a picture into a new file."""
        path = self._find(name)
        wanted = format.strip().lower().lstrip(".") or path.suffix.lower().lstrip(".")
        if wanted not in FORMATS:
            raise ValueError("I can write jpg, png and webp; say which one")
        if width < 0 or percent < 0 or (width and percent):
            raise ValueError("Give either a width in pixels or a percentage")
        if not (format or width or percent):
            raise ValueError("Say a new format, width or percentage")
        image = self._open(path)
        if width or percent:
            scale = percent / 100 if percent else width / image.width
            size = (max(1, round(image.width * scale)), max(1, round(image.height * scale)))
            if max(size) > MAX_SIDE:
                raise ValueError(f"That is larger than {MAX_SIDE} pixels")
            image = image.convert("RGBA").resize(size)
        kind, suffix = FORMATS[wanted]
        if kind == "JPEG":
            image = self._flat(image)
        elif image.mode not in {"RGB", "RGBA"}:
            image = image.convert("RGBA")
        target = self._save(image, path.stem, suffix, kind)
        return {"say": f"Saved {target.name}, {image.width} by {image.height}, in Pictures, Jarvis.",
                "verified": target.is_file() and self._open(target).size == image.size}

    def images_to_pdf(self, names: str = "", count: int = 0):
        """Put named pictures, or the newest few, into one PDF."""
        if names.strip():
            paths = [self._find(n) for n in re.split(r"\s*,\s*(?:and )?|\s+and\s+", names.strip()) if n]
        else:
            count = count or 2
            if not 1 <= count <= MAX_PAGES:
                raise ValueError(f"I can combine 1 to {MAX_PAGES} pictures")
            paths = self._images()[:count][::-1]  # oldest first reads as the order they were made
            if len(paths) < count:
                raise ValueError(f"I only found {len(paths)} pictures")
        if not 1 <= len(paths) <= MAX_PAGES:
            raise ValueError(f"I can combine 1 to {MAX_PAGES} pictures")
        pages = [self._flat(self._open(p)) for p in paths]
        target = self._save(pages[0], f"pictures-{datetime.now():%Y%m%d-%H%M%S}", ".pdf", "PDF",
                            save_all=True, append_images=pages[1:])
        listed = ", ".join(p.name for p in paths[:5])
        return {"say": f"Made {target.name} in Pictures, Jarvis, from {len(paths)} pictures: {listed}.",
                "verified": target.read_bytes()[:4] == b"%PDF"}

    def set_wallpaper(self, name: str = ""):
        """Change the desktop picture, keeping a way back to the old one."""
        if name.strip().casefold() == "previous":
            if not self._previous_wallpaper:
                raise ValueError("I have not changed the wallpaper since I started. "
                                 "Older ones are saved in Pictures, Jarvis.")
            path = Path(self._previous_wallpaper)
        else:
            path = self._find(name)
        if path.suffix.lower() == ".webp":
            path = self._save(self._open(path), path.stem, ".png", "PNG")
        old = self.wallpaper.get()
        kept = ""
        if old and Path(old).is_file():
            # Windows reuses its own cached file for the next wallpaper, so the old picture is copied first.
            suffix = Path(old).suffix or ".jpg"
            copy = self._new_file(f"previous-wallpaper-{datetime.now():%Y%m%d-%H%M%S}", suffix)
            shutil.copyfile(old, copy)
            kept = str(copy)
        self.wallpaper.set(str(path.resolve()))
        done = os.path.normcase(self.wallpaper.get()) == os.path.normcase(str(path.resolve()))
        self._previous_wallpaper = kept
        back = (f" The previous one was {Path(old).name}; I kept a copy as {Path(kept).name}. "
                "Say restore my wallpaper to go back." if kept else " There was no previous picture to keep.")
        return {"say": f"Wallpaper set to {path.name}." + back, "previous": kept, "verified": done}

    def accessibility_tool(self, tool: str, action: str = "open"):
        """Open or close the magnifier or the on-screen keyboard."""
        if tool not in ACCESS_TOOLS or action not in {"open", "close"}:
            raise ValueError("I can open or close the magnifier and the on-screen keyboard")
        exe, label = ACCESS_TOOLS[tool]
        running = self.launcher.running(exe)
        if running == (action == "open"):
            return {"say": f"{label} is already {'open' if running else 'closed'}.", "verified": True}
        (self.launcher.open if action == "open" else self.launcher.close)(exe)
        for _ in range(5):
            time.sleep(self.settle / 2)
            done = self.launcher.running(exe) == (action == "open")
            if done:
                break
        word = "open" if action == "open" else "closed"
        return {"say": f"{label} is {word}." if done else f"I asked Windows, but {label} is not {word} yet.",
                "verified": done}

    def tools(self):
        s, i = "string", "integer"
        return {
            "window_screenshot": Tool("Save a screenshot of only the active window to Pictures/Jarvis.",
                                      self.window_screenshot, {}),
            "screenshot_to_clipboard": Tool("Copy a screenshot to the clipboard.", self.screenshot_to_clipboard, {}),
            "pointer_colour": Tool("Name the colour under the mouse pointer.", self.pointer_colour, {}),
            "convert_image": Tool("Resize or convert (jpg, png, webp) a picture into a new file. Empty name means "
                                  "the newest.", self.convert_image,
                                  {"name": s, "format": s, "width": i, "percent": i}),
            "images_to_pdf": Tool("Combine pictures into one PDF: names separated by commas, or the newest count.",
                                  self.images_to_pdf, {"names": s, "count": i}),
            "set_wallpaper": Tool("Set the desktop wallpaper to a named or the newest picture; name 'previous' "
                                  "restores.", self.set_wallpaper, {"name": s}, (), True),
            "accessibility_tool": Tool("Open or close the magnifier or on-screen keyboard. tool: magnifier or "
                                       "keyboard; action: open or close.", self.accessibility_tool,
                                       {"tool": s, "action": s}, ("tool",)),
            "image_info": Tool("Dimensions, format and size of a picture. Empty name means the newest.",
                               self.image_info, {"name": s}),
        }
