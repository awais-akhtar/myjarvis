"""Opt-in round trip through Windows clipboard history. Original formats remain in RAM only."""
import argparse
import ctypes
from contextlib import contextmanager
from ctypes import wintypes

import win32clipboard as clip
import win32gui

from jarvis.tools.clipboard_history import ClipboardHistory
from jarvis.tools.skills_brain import BrainSkills, read_clipboard, write_clipboard
from jarvis.util.waiting import wait_until


@contextmanager
def opened(owner):
    def acquire():
        try:
            clip.OpenClipboard(owner)
            return True
        except (OSError, clip.error):
            return False
    wait_until(acquire, timeout=8, interval=.05)
    try:
        yield
    finally:
        clip.CloseClipboard()


def snapshot():
    formats = {}
    kind = 0
    while kind := clip.EnumClipboardFormats(kind):
        if kind not in (1, 7, 13, 16) and (kind < 49152 or clip.GetClipboardFormatName(kind) not in {
            "HTML Format", "Chromium internal source RFH token", "Chromium internal source URL"
        }):
            raise ValueError("Unsupported clipboard format. Test cancelled.")
        formats[kind] = clip.GetGlobalMemory(clip.GetClipboardDataHandle(kind))
    return formats


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--allow-roundtrip", action="store_true", required=True)
    parser.parse_args()
    duplicate = ctypes.windll.ole32.OleDuplicateData
    duplicate.argtypes = (wintypes.HANDLE, wintypes.UINT, wintypes.UINT)
    duplicate.restype = wintypes.HANDLE
    free = ctypes.windll.kernel32.GlobalFree
    free.argtypes = (wintypes.HANDLE,)
    owner = win32gui.CreateWindow("STATIC", "", 0, 0, 0, 0, 0, -3, 0, 0, None)
    handles = {}
    history = ClipboardHistory(read_clipboard, write_clipboard)
    try:
        with opened(owner):
            original = snapshot()
            for kind in original:
                handles[kind] = duplicate(clip.GetClipboardDataHandle(kind), kind, 2)
                if not handles[kind] or clip.GetGlobalMemory(handles[kind]) != original[kind]:
                    raise RuntimeError("Clipboard duplication failed before testing.")
            sequence = clip.GetClipboardSequenceNumber()
        if clip.GetClipboardSequenceNumber() != sequence:
            raise RuntimeError("Clipboard changed. Test cancelled.")
        try:
            write_clipboard("blue lighthouse")
            history.poll_once()
            assert BrainSkills().clipboard_transform("upper")["verified"]
            assert read_clipboard() == "BLUE LIGHTHOUSE"
            history.poll_once()
            assert "blue lighthouse" in history.get_item(2)["say"]
            history.paste_item(2)
            assert read_clipboard() == "blue lighthouse"
        finally:
            with opened(owner):
                clip.EmptyClipboard()
                for kind in original:
                    clip.SetClipboardData(kind, handles[kind])
                    del handles[kind]
            with opened(owner):
                if snapshot() != original:
                    raise RuntimeError("Clipboard restoration mismatch.")
            print(f"Verified byte-for-byte restoration of {len(original)} formats")
        print("PASS Windows clipboard transform, history and recall")
    finally:
        for handle in handles.values():
            if handle:
                free(handle)
        win32gui.DestroyWindow(owner)


if __name__ == "__main__":
    main()
