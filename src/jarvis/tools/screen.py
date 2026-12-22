"""Screen snapshots and guarded coordinate interaction."""
import base64
import ctypes
import io
import os
import time

from . import desktop, focus, reading


class ScreenSession:
    def __init__(self, controls):
        self.controls = controls
        self.snapshot = None
        self.revision = 0
        self.handle = None
        self.size = None
        self.image = None

    def capture(self):
        import pyautogui
        desktop._windows()
        active = desktop.active_window()
        image = pyautogui.screenshot()
        if desktop.active_window()["handle"] != active["handle"]:
            raise ValueError("The active window changed during capture. Capture again.")
        changes = None
        if self.image is not None and active["handle"] == self.handle and image.size == self.size:
            changes = self._changes(self.image, image)
        buffer = io.BytesIO()
        image.save(buffer, format="PNG")
        self.revision += 1
        self.snapshot = f"s{self.revision}"
        self.handle = active["handle"]
        self.size = image.size
        self.image = image
        return {"image": base64.b64encode(buffer.getvalue()).decode(), "snapshot": self.snapshot,
                "width": image.width, "height": image.height, "active_window": active, "changes": changes}

    def requires_approval(self, arguments):
        safe_labels = {"search", "find", "back", "previous"}
        label = arguments.get("label", "").casefold()
        if not self.controls.routine_enabled or label not in safe_labels:
            return True
        try:
            from pywinauto import Desktop
            target = Desktop(backend="uia").from_point(arguments["x"], arguments["y"])
            for _ in range(4):
                if target.element_info.name.casefold() == label:
                    return False
                target = target.parent()
        except Exception:
            pass
        return True

    def click(self, snapshot: str, x: int, y: int, label: str):
        if os.name != "nt" or not self.snapshot or snapshot != self.snapshot:
            raise ValueError("Screen snapshot expired. Capture the screen again.")
        if not label.strip():
            raise ValueError("A visible target label is required.")
        if not self.handle or not (0 <= x < self.size[0] and 0 <= y < self.size[1]):
            raise ValueError("Invalid screen coordinates or active window.")
        if desktop.active_window()["handle"] != self.handle:
            desktop.window_action(self.handle, "focus")
        root = self._window_at(x, y)
        if root != self.handle:
            # Another window may have been raised over the target since capture.
            focus.bring_to_front(self.handle)
            root = self._window_at(x, y)
        if root != self.handle or desktop.active_window()["handle"] != self.handle:
            raise ValueError(f"The target window changed: {self._title_of(root)!r} is at that point. "
                             "Capture the screen again.")
        self._check_accessible_label(x, y, label)
        import pyautogui
        from PIL import ImageChops, ImageStat
        box = (max(0, x - 12), max(0, y - 12), min(self.size[0], x + 13), min(self.size[1], y + 13))
        current = pyautogui.screenshot().crop(box).convert("RGB")
        previous = self.image.crop(box).convert("RGB")
        if max(ImageStat.Stat(ImageChops.difference(current, previous)).mean) > 15:
            raise ValueError("The target changed since capture. Capture the screen again.")
        result = desktop.input_action(self.handle, "click", x=x, y=y)
        previous, handle = self.image, self.handle
        self.snapshot = None
        self.image = None
        try:
            changed = self._visual_change(previous, handle, x, y)
        except Exception:
            changed = None
        return {**result, "visual_change": changed,
                "verification": "Capture the screen again to verify the requested result. "
                                "Do not repeat the click blindly."}

    @staticmethod
    def _window_at(x, y):
        """Top-level window that owns the screen point."""
        from ctypes import wintypes
        user32 = ctypes.windll.user32
        user32.WindowFromPoint.argtypes = [wintypes.POINT]
        user32.WindowFromPoint.restype = wintypes.HWND
        user32.GetAncestor.argtypes = [wintypes.HWND, wintypes.UINT]
        user32.GetAncestor.restype = wintypes.HWND
        return user32.GetAncestor(user32.WindowFromPoint(wintypes.POINT(x, y)), 2)

    @staticmethod
    def _title_of(handle):
        from ctypes import wintypes
        user32 = ctypes.windll.user32
        user32.GetWindowTextW.argtypes = [wintypes.HWND, wintypes.LPWSTR, ctypes.c_int]
        title = ctypes.create_unicode_buffer(256)
        user32.GetWindowTextW(handle, title, len(title))
        return title.value

    @staticmethod
    def _changes(before, after, ignore=None):
        """Localize changed pixels in matching frames. A difference alone cannot establish task success."""
        from PIL import ImageChops, ImageDraw
        diff = ImageChops.difference(before.convert("RGB"), after.convert("RGB"))
        red, green, blue = diff.split()
        mask = ImageChops.lighter(red, ImageChops.lighter(green, blue)).point([0] * 20 + [255] * 236)
        if ignore:
            x, y = ignore
            ImageDraw.Draw(mask).rectangle((x - 10, y - 10, x + 10, y + 10), fill=0)
        return {"bounds": mask.getbbox(), "pixels": mask.histogram()[255]}

    @staticmethod
    def _visual_change(previous, handle, x, y):
        """Measure foreground changes after a click without exposing new screenshots."""
        from ctypes import wintypes

        import pyautogui
        rect = wintypes.RECT()
        user32 = ctypes.windll.user32
        user32.GetWindowRect.argtypes = [wintypes.HWND, ctypes.POINTER(wintypes.RECT)]
        if not user32.GetWindowRect(handle, ctypes.byref(rect)):
            return None
        box = (max(0, rect.left), max(0, rect.top),
               min(previous.width, rect.right), min(previous.height, rect.bottom))
        if box[2] <= box[0] or box[3] <= box[1]:
            return None
        before = previous.crop(box).convert("RGB")
        deadline = time.monotonic() + 1.5
        while True:
            if desktop.active_window()["handle"] != handle:
                return True
            after = pyautogui.screenshot().crop(box).convert("RGB")
            delta = ScreenSession._changes(before, after, (x - box[0], y - box[1]))
            if delta["pixels"] >= max(30, before.width * before.height * 0.001):
                return True
            if time.monotonic() >= deadline:
                return False
            time.sleep(0.15)

    def locate_click(self, snapshot: str, label: str, locate):
        if snapshot != self.snapshot or self.image is None:
            raise ValueError("Screen snapshot expired. Capture the screen again.")
        if not label.strip():
            raise ValueError("A visible target label is required.")
        x, y = locate(base64.b64encode(reading._png(self.image)).decode(), label, *self.size)
        width, height = self.size
        if not (0 <= x < width and 0 <= y < height):
            raise ValueError("The visual target is outside the screenshot.")
        box = (max(0, x - 240), max(0, y - 150), min(width, x + 240), min(height, y + 150))
        crop = self.image.crop(box)
        png = reading._png(crop)
        cx, cy = locate(base64.b64encode(png).decode(), label, crop.width, crop.height)
        if not (0 <= cx < crop.width and 0 <= cy < crop.height):
            raise ValueError("The refined visual target is outside the crop.")
        matches = reading.find_phrase(reading.recognise(png), label)
        if len(matches) > 1:
            raise ValueError("Several labels match. Say show numbers and choose a target.")
        if matches:
            ox, oy = matches[0]
            if abs(cx - ox) > 60 or abs(cy - oy) > 24:
                raise ValueError("Vision and OCR disagree on the target. Say show numbers.")
        x, y = box[0] + cx, box[1] + cy
        return self.click(snapshot, x, y, label)

    @staticmethod
    def _check_accessible_label(x, y, label):
        """Use a visible UIA name when available, while allowing visual-only apps."""
        try:
            from pywinauto import Desktop
            target = Desktop(backend="uia").from_point(x, y).element_info
        except Exception:
            target = None
        if (target and target.control_type in {"Button", "MenuItem", "Hyperlink", "Edit"}
                and target.name and label.casefold() not in target.name.casefold()):
            raise ValueError("The located control has a different accessible label.")
