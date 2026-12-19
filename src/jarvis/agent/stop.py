"""Cancellation and a Windows global emergency hotkey."""
import os
import threading
from contextlib import contextmanager


class Stop:
    def __init__(self):
        self.event = threading.Event()
        self.paused = threading.Event()
        self.ready = threading.Event()
        self.registered = False
        self.thread = None
        self.thread_id = 0
        self.hotkey_disabled = threading.Event()
        self.hotkey_enabled = threading.Event()
        self.hotkey_lock = threading.Lock()

    def check(self):
        while self.paused.is_set() and not self.event.wait(0.05):
            pass
        if self.event.is_set():
            raise InterruptedError("Execution stopped")

    def stop(self):
        self.event.set()
        self.paused.clear()

    def toggle_pause(self):
        if self.event.is_set():
            return False
        if self.paused.is_set():
            self.paused.clear()
            return False
        self.paused.set()
        return True

    def start_hotkey(self):
        if os.name != "nt":
            return
        self.thread = threading.Thread(target=self._listen, daemon=True)
        self.thread.start()
        self.ready.wait(timeout=2)
        return self.registered

    def _listen(self):
        import ctypes
        from ctypes import wintypes
        user32 = ctypes.windll.user32
        self.thread_id = ctypes.windll.kernel32.GetCurrentThreadId()
        # Ctrl+S, with no key repeat.
        if not user32.RegisterHotKey(None, 1, 0x4000 | 0x0002, 0x53):
            self.ready.set()
            return
        self.registered = True
        self.hotkey_enabled.set()
        self.ready.set()
        try:
            msg = wintypes.MSG()
            while user32.GetMessageW(ctypes.byref(msg), None, 0, 0) > 0:
                if msg.message == 0x0312:
                    self.stop()
                elif msg.message == 0x8001:
                    user32.UnregisterHotKey(None, 1)
                    self.registered = False
                    self.hotkey_enabled.clear()
                    self.hotkey_disabled.set()
                elif msg.message == 0x8002:
                    self.registered = bool(user32.RegisterHotKey(None, 1, 0x4000 | 0x0002, 0x53))
                    self.hotkey_disabled.clear()
                    if self.registered:
                        self.hotkey_enabled.set()
        finally:
            user32.UnregisterHotKey(None, 1)

    @contextmanager
    def allow_ctrl_s(self):
        """Temporarily release Ctrl+S for Jarvis's own Save command."""
        if not self.thread_id:
            yield
            return
        with self.hotkey_lock:
            if not self.registered:
                yield
                return
            import ctypes
            user32 = ctypes.windll.user32
            if not user32.PostThreadMessageW(self.thread_id, 0x8001, 0, 0):
                raise RuntimeError("Could not release the global stop shortcut.")
            if not self.hotkey_disabled.wait(2):
                raise RuntimeError("Timed out releasing the global stop shortcut.")
            try:
                yield
            finally:
                if not user32.PostThreadMessageW(self.thread_id, 0x8002, 0, 0):
                    raise RuntimeError("Could not restore the global stop shortcut.")
                if not self.hotkey_enabled.wait(2):
                    raise RuntimeError("Timed out restoring the global stop shortcut.")

