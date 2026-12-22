"""Windows desktop operations using UI Automation and input fallback."""
import json
import os
import re
import shutil
import subprocess
import time
from pathlib import Path
from urllib.parse import urlsplit

from . import focus
from .keys import APP_SHORTCUTS, KEY_SEQUENCES

CLOSE_TIMEOUT_SECONDS = 10
VERSION_SUFFIX = re.compile(r"\s+(?:\d{4}|\d+(?:\.\d+)*|\(x\d+\))$")


def _windows():
    if os.name != "nt":
        raise RuntimeError("Desktop control requires Windows")
    from .desktop_access import require_interactive_desktop
    require_interactive_desktop()


def _windows_list():
    _windows()
    from pywinauto import Desktop
    return Desktop(backend="uia").windows()


def _window_title(handle):
    import ctypes
    from ctypes import wintypes
    if type(handle) is not int or handle <= 0 or not hasattr(ctypes, "windll"):
        return ""
    user32 = ctypes.windll.user32
    user32.GetWindowTextW.argtypes = [wintypes.HWND, wintypes.LPWSTR, ctypes.c_int]
    title = ctypes.create_unicode_buffer(1024)
    user32.GetWindowTextW(handle, title, len(title))
    return title.value


def list_windows():
    """Visible top-level windows, followed by any modal dialog that an application window owns."""
    windows = [{"title": w.window_text(), "handle": w.handle} for w in _windows_list() if w.window_text()]
    known = {w["handle"] for w in windows}
    for window in list(windows):
        popup = focus.modal_popup(window["handle"])
        title = _window_title(popup) if popup and popup not in known else ""
        if title:
            known.add(popup)
            windows.append({"title": title, "handle": popup, "owner": window["handle"]})
    return windows


def active_window():
    _windows()
    import ctypes
    from ctypes import wintypes
    user32 = ctypes.windll.user32
    user32.GetForegroundWindow.restype = wintypes.HWND
    deadline = time.monotonic() + OVERLAY_WAIT_SECONDS
    while True:
        handle = user32.GetForegroundWindow()
        title = _window_title(handle)
        # Jarvis's own click ripple holds the foreground for a few milliseconds; it is never the window to act on.
        if title not in OVERLAY_TITLES or time.monotonic() >= deadline:
            return {"handle": handle, "title": title}
        time.sleep(0.02)


def target_window():
    """The window the user is working in: the frontmost titled window that does not belong to Jarvis."""
    _windows()
    import ctypes
    from ctypes import wintypes
    user32 = ctypes.windll.user32
    for function in (user32.GetForegroundWindow, user32.GetTopWindow, user32.GetWindow):
        function.restype = wintypes.HWND
    user32.GetTopWindow.argtypes = [wintypes.HWND]
    user32.GetWindow.argtypes = [wintypes.HWND, wintypes.UINT]
    user32.GetWindowThreadProcessId.argtypes = [wintypes.HWND, ctypes.POINTER(wintypes.DWORD)]
    for function in (user32.IsWindowVisible, user32.IsIconic):
        function.argtypes = [wintypes.HWND]

    def usable(handle):
        owner = wintypes.DWORD()
        user32.GetWindowThreadProcessId(handle, ctypes.byref(owner))
        title = _window_title(handle)
        return bool(owner.value != os.getpid() and user32.IsWindowVisible(handle)
                    and not user32.IsIconic(handle) and title and title != "Program Manager")

    handle = user32.GetForegroundWindow()
    if not handle or not usable(handle):
        handle = user32.GetTopWindow(None)
        while handle and not usable(handle):
            handle = user32.GetWindow(handle, 2)  # GW_HWNDNEXT: the next window down the z-order
    if not handle:
        raise RuntimeError("No application window is open to act on.")
    return {"handle": handle, "title": _window_title(handle)}


def list_apps():
    _windows()
    roots = [Path(os.environ.get("PROGRAMDATA", r"C:\ProgramData")),
             Path(os.environ["APPDATA"])]
    apps = {}
    for root in roots:
        menu = root / "Microsoft/Windows/Start Menu/Programs"
        for shortcut in menu.rglob("*.lnk"):
            apps.setdefault(shortcut.stem.casefold(), ("shortcut", str(shortcut)))
    command = ("[Console]::OutputEncoding = [Text.UTF8Encoding]::new(); "
               "@(Get-StartApps | Select-Object Name, AppID) | ConvertTo-Json -Compress")
    try:
        completed = subprocess.run(
            ["powershell.exe", "-NoProfile", "-NonInteractive", "-Command", command],
            capture_output=True, text=True, encoding="utf-8", errors="replace",
            timeout=8, creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0))
        if completed.returncode == 0 and len(completed.stdout) <= 1_000_000:
            rows = json.loads(completed.stdout)
            if isinstance(rows, dict):
                rows = [rows]
            for row in rows:
                if isinstance(row, dict) and isinstance(row.get("Name"), str):
                    app_id = row.get("AppID")
                    if isinstance(app_id, str) and app_id:
                        apps.setdefault(row["Name"].casefold(), ("appid", app_id))
    except (OSError, ValueError, subprocess.TimeoutExpired):
        pass
    return apps


def resolve_app(name: str, apps: dict):
    """Find the installed application a spoken name refers to.

    Matching goes from strict to loose: the exact name, the name without a version suffix ("Word" for
    "Word 2016"), then a whole word inside the name ("Chrome" for "Google Chrome"). A loose match must be unique.
    """
    query = name.casefold().strip()
    if query in apps:
        return apps[query]
    tiers = (lambda n: VERSION_SUFFIX.sub("", n) == query, lambda n: query in re.split(r"[\s\-_]+", n))
    for matches in tiers:
        found = [n for n in apps if matches(n)]
        if len(found) == 1:
            return apps[found[0]]
        if found:
            raise ValueError(f"{name!r} matches several applications: {sorted(found)[:6]}")
    raise ValueError("Application not found in Windows installed apps")


def open_app(app: str):
    _windows()
    allowed = {"notepad": "notepad.exe", "calculator": "calc.exe",
               "explorer": "explorer.exe", "vscode": "code"}
    name = app.casefold().strip()
    if name not in allowed:
        kind, target = resolve_app(name, list_apps())
        if kind == "shortcut":
            os.startfile(target)
        else:
            explorer = shutil.which("explorer.exe")
            if not explorer:
                raise RuntimeError("Windows Explorer is unavailable")
            subprocess.Popen([explorer, "shell:AppsFolder\\" + target], shell=False)
        return {"launched": app, "say": f"Opened {app}."}
    executable = shutil.which(allowed[name])
    if not executable:
        raise RuntimeError(f"{app} is not available on PATH")
    subprocess.Popen([executable], shell=False)
    return {"launched": app, "say": f"Opened {app}."}


def window_action(handle: int, action: str):
    _windows()
    if action == "repaint":
        import win32con
        import win32gui
        if focus.foreground_handle() != handle or focus.modal_popup(handle):
            raise ValueError("The target is no longer the active application")
        flags = win32con.RDW_INVALIDATE | win32con.RDW_ALLCHILDREN | win32con.RDW_FRAME
        win32gui.RedrawWindow(handle, None, None, flags)
        return {"action": action, "handle": handle, "say": "Requested a redraw."}
    from pywinauto import Desktop
    window = Desktop(backend="uia").window(handle=handle)
    if action == "focus":
        focus.bring_to_front(handle)
    elif action in focus.SHOW_STATES:
        done = focus.show(handle, action)
        return {"action": action, "handle": handle, "verified": done,
                "say": f"{action.capitalize()} done." if done else f"The window did not {action}."}
    elif action == "close":
        import ctypes
        import time
        from ctypes import wintypes
        user32 = ctypes.windll.user32
        for function in (user32.IsWindow, user32.IsWindowVisible):
            function.argtypes = [wintypes.HWND]
            function.restype = wintypes.BOOL

        def is_open():
            # Some applications keep a hidden window object after the user-visible window closes.
            return bool(user32.IsWindow(handle) and user32.IsWindowVisible(handle))

        try:
            window.close()
        except Exception:
            if is_open():
                raise
        deadline = time.monotonic() + CLOSE_TIMEOUT_SECONDS
        while is_open():
            if time.monotonic() >= deadline:
                return {"action": action, "handle": handle, "verified": False,
                        "say": "The window is still open; it may be asking you something."}
            time.sleep(0.05)
    else:
        raise ValueError("Unknown window action")
    said = "Window closed." if action == "close" else "Window focused."
    return {"action": action, "handle": handle, "verified": True, "say": said}


def input_action(handle: int, action: str, x: int = 0, y: int = 0, text: str = "",
                 amount: int = 0, cancel_event=None, pause_event=None):
    _windows()
    if active_window()["handle"] != handle:
        raise ValueError("The expected window is no longer active")
    if action == "click":
        import pyautogui as gui
        gui.FAILSAFE = True
        gui.click(x, y)
    elif action == "type":
        if len(text) > 500:
            raise ValueError("Type at most 500 characters per action")
        type_unicode(handle, text, cancel_event, pause_event)
    elif action == "scroll":
        import pyautogui as gui
        gui.FAILSAFE = True
        gui.scroll(amount, x=x, y=y)
    elif action == "draw":
        draw_shape(handle, text)
    else:
        raise ValueError("Unknown input action")
    said = {"type": "Typed.", "click": "Clicked.", "scroll": "Scrolled.", "draw": "Drawn."}[action]
    return {"performed": action, "say": said}


MAX_SHAPES = 4
OVERLAY_TITLES = {"tk", "Jarvis click ripple", "Jarvis highlight"}
OVERLAY_WAIT_SECONDS = 0.5
MIN_CANVAS = 120  # pixels; a smaller white patch is not a canvas
INK_LEVEL = 100  # a pixel darker than this counts as ink
KEY_SETTLE_SECONDS = 0.5
NEW_TAB_WAIT_SECONDS = 2.5
NEW_DOCUMENT_KEYS = {"ctrl+n", "ctrl+t", "ctrl+shift+n", "ctrl+shift+t"}
SHAPES = {  # corner points of each shape as fractions of the window's drawing area, in drawing order
    "line": [(0.30, 0.50), (0.70, 0.50)],
    "square": [(0.40, 0.40), (0.60, 0.40), (0.60, 0.60), (0.40, 0.60), (0.40, 0.40)],
    "rectangle": [(0.30, 0.40), (0.70, 0.40), (0.70, 0.60), (0.30, 0.60), (0.30, 0.40)],
    "triangle": [(0.50, 0.35), (0.65, 0.65), (0.35, 0.65), (0.50, 0.35)],
    "cross": [(0.35, 0.35), (0.65, 0.65), (0.50, 0.50), (0.65, 0.35), (0.35, 0.65)],
}


def shape_names(text: str) -> list[str]:
    """Shape names in a phrase such as "a square and a triangle" or "square, cross"."""
    words = [re.sub(r"^(?:a|an|the)\s+", "", part.strip().lower()) for part in re.split(r",| and ", text)]
    return [word for word in words if word]


def canvas_area(rect) -> tuple[int, int, int, int] | None:
    """Screen box (left, top, right, bottom) of the large white drawing canvas inside a window, or None.

    The canvas is the biggest pure-white area below the toolbar. A strip is left out at the top, where the white
    colour swatch sits, and at the bottom, where the status bar is.
    """
    from PIL import ImageGrab
    left, top = rect.left + int(rect.width() * 0.08), rect.top + int(rect.height() * 0.28)
    right, bottom = rect.right - int(rect.width() * 0.08), rect.bottom - int(rect.height() * 0.10)
    image = ImageGrab.grab(bbox=(left, top, right, bottom)).convert("L")
    box = image.point(lambda value: 255 if value >= 252 else 0).getbbox()
    if not box or box[2] - box[0] < MIN_CANVAS or box[3] - box[1] < MIN_CANVAS:
        return None
    return left + box[0], top + box[1], left + box[2], top + box[3]


def _ink(area) -> int:
    """How many dark pixels the canvas holds."""
    from PIL import ImageGrab
    image = ImageGrab.grab(bbox=area).convert("L")
    return sum(1 for value in image.getdata() if value < INK_LEVEL)


def draw_shape(handle: int, shape: str):
    """Drag the mouse through each named shape inside the window's white canvas, and confirm that ink appeared.

    With several shapes, each gets its own vertical band so that they do not draw over one another.
    """
    from pywinauto import Desktop

    from .mouse import drag_path
    names = shape_names(shape)
    if not names or len(names) > MAX_SHAPES or any(name not in SHAPES for name in names):
        raise ValueError("Shapes: " + ", ".join(SHAPES))
    rect = Desktop(backend="uia").window(handle=handle).rectangle()
    area = canvas_area(rect)
    if area is None:
        raise ValueError("No white drawing canvas was found in the window")
    left, top, width, height = area[0], area[1], area[2] - area[0], area[3] - area[1]
    before = _ink(area)
    for index, name in enumerate(names):
        drag_path([(int(left + width * (index + px) / len(names)), int(top + height * py)) for px, py in SHAPES[name]])
    if _ink(area) <= before:
        raise ValueError("Nothing was drawn on the canvas")


def type_unicode(handle: int, text: str, cancel_event=None, pause_event=None):
    """Send UTF-16 keyboard input to the verified foreground window."""
    import ctypes
    import time
    from ctypes import wintypes

    class MouseInput(ctypes.Structure):
        _fields_ = [("dx", wintypes.LONG), ("dy", wintypes.LONG),
                    ("mouseData", wintypes.DWORD), ("dwFlags", wintypes.DWORD),
                    ("time", wintypes.DWORD), ("dwExtraInfo", ctypes.c_size_t)]

    class KeyboardInput(ctypes.Structure):
        _fields_ = [("wVk", wintypes.WORD), ("wScan", wintypes.WORD),
                    ("dwFlags", wintypes.DWORD), ("time", wintypes.DWORD),
                    ("dwExtraInfo", ctypes.c_size_t)]

    class HardwareInput(ctypes.Structure):
        _fields_ = [("uMsg", wintypes.DWORD), ("wParamL", wintypes.WORD),
                    ("wParamH", wintypes.WORD)]

    class InputUnion(ctypes.Union):
        _fields_ = [("mi", MouseInput), ("ki", KeyboardInput), ("hi", HardwareInput)]

    class Input(ctypes.Structure):
        _fields_ = [("type", wintypes.DWORD), ("data", InputUnion)]

    sender = ctypes.windll.user32.SendInput
    sender.argtypes = [wintypes.UINT, ctypes.POINTER(Input), ctypes.c_int]
    sender.restype = wintypes.UINT
    for character in text:
        while pause_event and pause_event.is_set():
            if cancel_event and cancel_event.wait(0.05):
                raise InterruptedError("Typing stopped")
            if not cancel_event:
                time.sleep(0.05)
        if cancel_event and cancel_event.is_set():
            raise InterruptedError("Typing stopped")
        if active_window()["handle"] != handle:
            raise ValueError("The expected window is no longer active")
        encoded = character.encode("utf-16-le")
        units = [int.from_bytes(encoded[i:i + 2], "little") for i in range(0, len(encoded), 2)]
        sequence = []
        for scan in units:
            sequence.extend((
                Input(1, InputUnion(ki=KeyboardInput(0, scan, 0x0004, 0, 0))),
                Input(1, InputUnion(ki=KeyboardInput(0, scan, 0x0004 | 0x0002, 0, 0)))))
        events = (Input * len(sequence))(*sequence)
        if sender(len(sequence), events, ctypes.sizeof(Input)) != len(sequence):
            raise RuntimeError("Windows rejected Unicode keyboard input.")
        time.sleep(0.04)  # quicker paces garbled letters in Windows 11 Notepad while the model was busy
    # Give the foreground app time to consume its final queued key events
    # before a following command such as Save is dispatched.
    if text:
        time.sleep(0.15)


def app_shortcut(command: str):
    import psutil
    import win32gui
    import win32process

    executable, key = APP_SHORTCUTS[command]
    handle = active_window()["handle"]
    _, pid = win32process.GetWindowThreadProcessId(handle)
    if psutil.Process(pid).name().casefold() != executable:
        raise ValueError(f"Bring {executable} to the front first")
    if executable == "explorer.exe" and win32gui.GetClassName(handle) not in {"CabinetWClass", "ExploreWClass"}:
        raise ValueError("Bring a File Explorer folder to the front first")
    return press_key(handle, key)


def press_key(handle: int, key: str):
    """Send a bounded navigation or editing shortcut to the active window."""
    _windows()
    if key not in KEY_SEQUENCES:
        raise ValueError("Unsupported key or shortcut")
    if active_window()["handle"] != handle:
        raise ValueError("The expected window is no longer active")
    import time

    import pyautogui
    before = active_window()["title"]
    pyautogui.hotkey(*KEY_SEQUENCES[key])
    if key in NEW_DOCUMENT_KEYS:
        # A new tab appears about a second later; typing before then lands in the tab that was open.
        deadline = time.monotonic() + NEW_TAB_WAIT_SECONDS
        while active_window()["title"] == before and time.monotonic() < deadline:
            time.sleep(0.1)
    time.sleep(KEY_SETTLE_SECONDS)
    return {"pressed": key, "handle": handle, "say": f"Pressed {key}."}


def open_url(url: str):
    """Open a web address in the user's own default browser, where they can see it."""
    _windows()
    parts = urlsplit(url)
    if parts.scheme not in {"http", "https"} or not parts.hostname or parts.username or len(url) > 2000:
        raise ValueError("Only plain http or https addresses can be opened")
    os.startfile(url)
    return {"opened": url, "say": f"Opened {parts.hostname}."}


# Spoken page name -> Settings address. Pages only open; nothing here changes a setting.
SETTINGS_PAGES = {
    "sound": "sound", "display": "display", "bluetooth": "bluetooth", "wifi": "network-wifi",
    "apps": "appsfeatures", "notifications": "notifications", "windows update": "windowsupdate",
    "update": "windowsupdate", "privacy": "privacy", "battery": "batterysaver", "storage": "storagesense",
    "network": "network", "personalization": "personalization", "accounts": "yourinfo", "time": "dateandtime",
    "default apps": "defaultapps", "power": "powersleep", "about": "about", "keyboard": "typing",
    "mouse": "mousetouchpad", "printers": "printers", "vpn": "network-vpn", "night light": "nightlight",
    "taskbar": "taskbar", "startup apps": "startupapps", "location": "privacy-location",
    "camera": "privacy-webcam", "microphone": "privacy-microphone", "accessibility": "easeofaccess",
    "background": "personalization-background", "themes": "themes", "colors": "personalization-colors",
    "language": "regionlanguage", "optional features": "optionalfeatures", "recovery": "recovery",
}


def open_settings(page: str):
    _windows()
    if page not in SETTINGS_PAGES:
        raise ValueError("Supported pages: " + ", ".join(SETTINGS_PAGES))
    os.startfile("ms-settings:" + SETTINGS_PAGES[page])
    return {"opened": page, "say": f"Opened {page} settings."}



