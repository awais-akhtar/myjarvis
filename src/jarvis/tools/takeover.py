"""The person always wins: moving the mouse, or pressing Escape twice, takes control back from Jarvis at once.

Windows marks every mouse move and key press made by a program (as Jarvis does when it clicks) as "injected", and
leaves hardware input unmarked. Two low-level hooks read that mark, so Jarvis's own gliding pointer and its own Escape
presses never count, and no list of "places where Jarvis moves the mouse" has to be kept in step with the code.

The rules are kept apart from the hooks so they can be tested with made-up events: ``Takeover.handle`` takes one event
and says whether it ended the task. Hooks are only installed by the desktop app, never by tests or scripts.
"""
import contextlib
import ctypes
import threading
import time
from ctypes import wintypes

MOVE_PIXELS = 30  # how far the hand must travel, within MOVE_WINDOW, to count as taking over rather than a bump
MOVE_WINDOW = 0.6
ESCAPE_WINDOW = 0.9  # two presses closer together than this are a double press
VK_ESCAPE = 0x1B

WH_KEYBOARD_LL, WH_MOUSE_LL = 13, 14
WM_KEYDOWN, WM_KEYUP, WM_SYSKEYDOWN, WM_SYSKEYUP, WM_MOUSEMOVE = 0x100, 0x101, 0x104, 0x105, 0x200
LLKHF_INJECTED, LLMHF_INJECTED = 0x10, 0x01
WM_QUIT = 0x12


class Takeover:
    """Counts the person's own input while Jarvis is acting, and stops Jarvis when it means "mine"."""

    def __init__(self, stop, clock=time.monotonic, on_takeover=None):
        self.stop, self.clock, self.on_takeover = stop, clock, on_takeover
        self.enabled = True
        self.reason = ""
        self._depth = 0
        self._tripped = False
        self._lock = threading.Lock()
        self._reset()
        self._hooks = None

    # ---- when it listens
    def arm(self):
        with self._lock:
            if self._depth == 0:
                self._reset()
                self._tripped = False
                self.reason = ""
            self._depth += 1

    def disarm(self):
        with self._lock:
            self._depth = max(0, self._depth - 1)

    @contextlib.contextmanager
    def watching(self):
        """Listen while Jarvis acts. Nested uses (a plan around its steps) listen until the outermost one ends."""
        self.arm()
        try:
            yield
        finally:
            self.disarm()

    @property
    def armed(self) -> bool:
        return self.enabled and self._depth > 0 and not self._tripped

    # ---- the rules
    def _reset(self):
        self._last = None
        self._travel = 0.0
        self._window_start = 0.0
        self._presses: list[float] = []
        self._held = False

    def handle(self, kind: str, injected: bool, x: int = 0, y: int = 0, down: bool = True) -> str:
        """Feed one event ("move" with x, y, or "escape" with down); "mouse" or "escape" says it ended the task."""
        if not self.armed:
            return ""
        if kind == "move":
            return self._moved(injected, x, y)
        if kind == "escape" and not injected:
            return self._escaped(down)
        return ""

    def _moved(self, injected: bool, x: int, y: int) -> str:
        here, before = (x, y), self._last
        self._last = here
        if injected or before is None:
            return ""  # Jarvis's own move, or the first sight of where the pointer is
        now = self.clock()
        if now - self._window_start > MOVE_WINDOW:
            self._window_start, self._travel = now, 0.0
        self._travel += ((x - before[0]) ** 2 + (y - before[1]) ** 2) ** 0.5
        return self._trip("mouse") if self._travel >= MOVE_PIXELS else ""

    def _escaped(self, down: bool) -> str:
        if not down:
            self._held = False
            return ""
        if self._held:
            return ""  # keeping the key down repeats it; that is one press
        self._held = True
        now = self.clock()
        self._presses = [t for t in self._presses if now - t <= ESCAPE_WINDOW] + [now]
        return self._trip("escape") if len(self._presses) >= 2 else ""

    def _trip(self, reason: str) -> str:
        self._tripped, self.reason = True, reason
        self.stop.stop()
        if self.on_takeover is not None:
            with contextlib.suppress(Exception):  # telling the person must never undo the stop
                self.on_takeover(reason)
        return reason

    # ---- the Windows hooks
    def start(self) -> bool:
        """Install the hooks on their own thread; False when Windows refuses (Jarvis then keeps its Stop button)."""
        if self._hooks is not None:
            return True
        self._hooks = _Hooks(self.handle)
        return self._hooks.start()

    def close(self):
        if self._hooks is not None:
            self._hooks.close()
            self._hooks = None


class _KeyboardEvent(ctypes.Structure):
    _fields_ = [("vkCode", wintypes.DWORD), ("scanCode", wintypes.DWORD), ("flags", wintypes.DWORD),
                ("time", wintypes.DWORD), ("dwExtraInfo", ctypes.c_size_t)]


class _MouseEvent(ctypes.Structure):
    _fields_ = [("x", wintypes.LONG), ("y", wintypes.LONG), ("mouseData", wintypes.DWORD),
                ("flags", wintypes.DWORD), ("time", wintypes.DWORD), ("dwExtraInfo", ctypes.c_size_t)]


def read_key(w_param: int, l_param: int):
    """(virtual key, is a press, was sent by a program) from a keyboard hook message."""
    event = _KeyboardEvent.from_address(l_param)
    return event.vkCode, w_param in (WM_KEYDOWN, WM_SYSKEYDOWN), bool(event.flags & LLKHF_INJECTED)


def read_mouse(w_param: int, l_param: int):
    """(x, y, was sent by a program) for a pointer move, else None."""
    if w_param != WM_MOUSEMOVE:
        return None
    event = _MouseEvent.from_address(l_param)
    return event.x, event.y, bool(event.flags & LLMHF_INJECTED)


class _Hooks:
    """Owns the hook thread. Callbacks do almost nothing, because Windows gives a hook only a moment to answer."""

    def __init__(self, handle):
        self.handle, self.thread_id, self.ready, self.installed = handle, 0, threading.Event(), False
        self.thread = None

    def start(self) -> bool:
        self.thread = threading.Thread(target=self._run, name="takeover-hooks", daemon=True)
        self.thread.start()
        self.ready.wait(timeout=2)
        return self.installed

    def close(self):
        if self.thread_id:
            ctypes.windll.user32.PostThreadMessageW(self.thread_id, WM_QUIT, 0, 0)

    def _run(self):
        user32 = ctypes.windll.user32
        proc_type = ctypes.WINFUNCTYPE(ctypes.c_ssize_t, ctypes.c_int, wintypes.WPARAM, wintypes.LPARAM)
        user32.CallNextHookEx.argtypes = [wintypes.HHOOK, ctypes.c_int, wintypes.WPARAM, wintypes.LPARAM]
        user32.CallNextHookEx.restype = ctypes.c_ssize_t
        user32.SetWindowsHookExW.restype = wintypes.HHOOK
        user32.SetWindowsHookExW.argtypes = [ctypes.c_int, proc_type, wintypes.HINSTANCE, wintypes.DWORD]

        def keyboard(code, w_param, l_param):
            with contextlib.suppress(Exception):  # a hook that raises would be dropped by Windows
                if code >= 0:
                    vk, down, injected = read_key(w_param, l_param)
                    if vk == VK_ESCAPE:
                        self.handle("escape", injected, down=down)
            return user32.CallNextHookEx(None, code, w_param, l_param)

        def mouse(code, w_param, l_param):
            with contextlib.suppress(Exception):
                if code >= 0 and (found := read_mouse(w_param, l_param)):
                    self.handle("move", found[2], x=found[0], y=found[1])
            return user32.CallNextHookEx(None, code, w_param, l_param)

        keep = (proc_type(keyboard), proc_type(mouse))  # must stay referenced or the callbacks are freed
        module = ctypes.windll.kernel32.GetModuleHandleW(None)
        hooks = [user32.SetWindowsHookExW(WH_KEYBOARD_LL, keep[0], module, 0),
                 user32.SetWindowsHookExW(WH_MOUSE_LL, keep[1], module, 0)]
        self.thread_id = ctypes.windll.kernel32.GetCurrentThreadId()
        self.installed = all(hooks)
        self.ready.set()
        try:
            message = wintypes.MSG()
            while self.installed and user32.GetMessageW(ctypes.byref(message), None, 0, 0) > 0:
                pass
        finally:
            for hook in hooks:
                if hook:
                    user32.UnhookWindowsHookEx(hook)
