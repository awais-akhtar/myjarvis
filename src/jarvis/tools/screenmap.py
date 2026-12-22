"""Reading a window from Windows' own accessibility tree: names, kinds and positions of every control, with no picture.

One cached request returns a few hundred controls in about a tenth of a second, several times faster than taking a
screenshot and recognising its text, and the words are exact. Windows whose controls are not exposed (drawings,
games, some custom-drawn programs) return little, and the caller then falls back to reading the screen as an image.
"""
import contextlib
import re
import threading
from typing import NamedTuple

MAX_ELEMENTS = 1500
TYPES = {50000: "Button", 50002: "CheckBox", 50003: "ComboBox", 50004: "Edit", 50005: "Hyperlink", 50006: "Image",
         50007: "ListItem", 50008: "List", 50011: "MenuItem", 50013: "RadioButton", 50019: "TabItem",
         50020: "Text", 50024: "TreeItem", 50031: "SplitButton", 50025: "Custom", 50026: "Group",
         50032: "Window", 50033: "Pane"}
CLICKABLE = {"Button", "CheckBox", "ComboBox", "Edit", "Hyperlink", "ListItem", "MenuItem", "RadioButton", "TabItem",
             "TreeItem", "SplitButton"}
DUPLICATE_PIXELS = 12  # a list item and the text inside it are one thing to point at
_ui = threading.local()  # a COM object belongs to the thread that made it


class Element(NamedTuple):
    kind: str
    name: str
    x: int  # centre, in screen pixels
    y: int
    width: int
    height: int
    enabled: bool


def _join_com():
    """Make this thread usable for COM. A thread another library already set up is left as it is."""
    import comtypes
    with contextlib.suppress(OSError):  # "cannot change thread mode": COM already runs here, which is enough
        comtypes.CoInitialize()


def _automation():
    if not hasattr(_ui, "parts"):
        import comtypes.client as client
        _join_com()
        client.GetModule("UIAutomationCore.dll")
        from comtypes.gen import UIAutomationClient as U
        ui = client.CreateObject("{ff48dba4-60ef-4201-aa87-54103eef594e}", interface=U.IUIAutomation)
        request = ui.CreateCacheRequest()
        for prop in (U.UIA_NamePropertyId, U.UIA_BoundingRectanglePropertyId, U.UIA_ControlTypePropertyId,
                     U.UIA_IsOffscreenPropertyId, U.UIA_IsEnabledPropertyId):
            request.AddProperty(prop)
        _ui.parts = (ui, U, request)
    return _ui.parts


def box(handle: int) -> tuple[int, int, int, int]:
    """The window's left, top, right and bottom on screen."""
    import ctypes
    from ctypes import wintypes
    rect = wintypes.RECT()
    if not ctypes.windll.user32.GetWindowRect(wintypes.HWND(handle), ctypes.byref(rect)):
        raise ValueError("The window is no longer available")
    return rect.left, rect.top, rect.right, rect.bottom


def read(handle: int) -> list[Element]:
    """Every visible control of the window, named ones first by position (top to bottom, left to right)."""
    _join_com()
    ui, U, request = _automation()
    try:
        found = ui.ElementFromHandle(handle).FindAllBuildCache(
            U.TreeScope_Descendants, ui.CreateTrueCondition(), request)
    except Exception:  # the window closed, or its program does not answer
        return []
    elements = []
    for index in range(min(found.Length, MAX_ELEMENTS)):
        try:
            item = found.GetElement(index)
            box = item.CachedBoundingRectangle
            width, height = box.right - box.left, box.bottom - box.top
            if item.CachedIsOffscreen or width < 3 or height < 3:
                continue
            name = (item.CachedName or "").strip()
            kind = TYPES.get(item.CachedControlType, "Other")
            elements.append(Element(kind, name, box.left + width // 2, box.top + height // 2, width, height,
                                    bool(item.CachedIsEnabled)))
        except Exception:  # a control can vanish while it is being read
            continue
    return sorted(elements, key=lambda e: (e.y // 8, e.x))


def _distinct(elements: list[Element]) -> list[Element]:
    kept = []
    for element in elements:
        if not any(abs(element.x - k.x) <= DUPLICATE_PIXELS and abs(element.y - k.y) <= DUPLICATE_PIXELS
                   for k in kept):
            kept.append(element)
    return kept


def find(text: str, handle: int, *, elements: list[Element] | None = None) -> list[Element]:
    """The controls that carry these words: exact names if any, else names containing them. Never guesses."""
    wanted = re.sub(r"\s+", " ", text.strip().casefold())
    everything = [e for e in (elements if elements is not None else read(handle)) if e.name and e.enabled]
    exact = [e for e in everything if re.sub(r"\s+", " ", e.name.casefold()) == wanted]
    close = exact or [e for e in everything if wanted in e.name.casefold() and len(e.name) <= len(wanted) + 40]
    return _distinct(close)


def clickable(handle: int) -> list[Element]:
    """Everything a person could press or open in the window, named or not, in reading order."""
    return _distinct([e for e in read(handle) if e.kind in CLICKABLE and e.enabled])


def mentions(text: str, handle: int) -> bool:
    """Whether any control's name contains these words, anywhere in the window."""
    wanted = text.strip().casefold()
    return any(wanted in e.name.casefold() for e in read(handle) if e.name)


def focused_text(limit: int = 2000) -> str:
    """The words in the box the person is typing in, or "" when the window will not say. Password boxes give nothing."""
    try:
        ui, U, _ = _automation()
        element = ui.GetFocusedElement()
        if element.CurrentIsPassword:
            return ""
        for pattern, interface, read in ((U.UIA_ValuePatternId, U.IUIAutomationValuePattern,
                                          lambda p: p.CurrentValue),
                                         (U.UIA_TextPatternId, U.IUIAutomationTextPattern,
                                          lambda p: p.DocumentRange.GetText(limit))):
            try:
                found = read(element.GetCurrentPattern(pattern).QueryInterface(interface))
            except Exception:
                continue
            if found and found.strip():
                return found.strip()[:limit]
    except Exception:
        pass
    return ""
