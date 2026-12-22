"""Steering the screen by voice, the way one tells a person: "scroll down", "no, the other one", "play this".

``Steering`` remembers the last scroll, the choices offered for the last request, which of them was taken and what was
clicked, so a short follow-up makes sense. Screen reading, mouse, keyboard and windows are injected; the real ones are
used when none is given. Buttons that agree, pay, subscribe or sign in are never pressed, whatever was asked.
"""
import json
import re
import time
from pathlib import Path
from typing import NamedTuple

from .base import Tool
from .writing import CHATS

NOTCHES = {"small": 1, "normal": 4, "big": 12}
MAX_TABS = 20
SPOKEN_KEYS = {"ctrl+backspace": "Deleted the last word.", "alt+up": "Up one level.",
               "ctrl+home": "At the top.", "ctrl+end": "At the bottom.",
               "ctrl+p": "Print dialog opened.", "ctrl+plus": "Bigger.", "ctrl+minus": "Smaller.",
               "left": "Back a little.",
               "right": "Forward a little."} | {f"ctrl+{n}": f"Tab {n}." for n in range(1, 10)}
CHROME_PIXELS = 120  # a browser's own tab strip and address bar; never part of the page
BIG_AREA = 8000  # thumbnails, cards and buttons; smaller things are only counted when nothing bigger is there
ROW_BAND = 24
SHORT_NAME = 40
SETTLE_SECONDS = 0.8
SEND_NAMES = frozenset({"send", "send message", "send email", "send now", "post", "submit", "publish"})
MAIL = re.compile(r"outlook|gmail|inbox|\bmail\b|new message|compose", re.I)
BACK_SECONDS = 120  # later than this, going back could undo the person's own work
ORDINALS = {"first": 0, "second": 1, "third": 2, "fourth": 3, "fifth": 4, "last": -1}
EDGES = ("right", "left", "top", "bottom")
FORBIDDEN = re.compile(
    r"\b(?:accept|agree|allow|activate|install|buy|pay|payment|subscribe|purchase|checkout|check out|place order|"
    r"order now|rent|sign[- ]?in|sign[- ]?up|log[- ]?in|turn on|enable|authori[sz]e|donate|upgrade|free trial|"
    r"continue with (?:google|apple|microsoft|facebook))\b", re.I)
BROWSER = re.compile(r"[-\u2013\u2014] (?:(?:personal|work|profile \d+) [-\u2013\u2014] )?"
                     r"(?:google chrome|microsoft edge|mozilla firefox|brave|opera|vivaldi)$", re.I)
SITES = {"youtube": "youtube.com", "netflix": "netflix.com", "google": "google.com", "gmail": "mail.google.com",
         "github": "github.com", "amazon": "amazon.com", "facebook": "facebook.com", "instagram": "instagram.com",
         "twitter": "x.com", "x": "x.com", "linkedin": "linkedin.com", "wikipedia": "wikipedia.org",
         "reddit": "reddit.com", "chatgpt": "chatgpt.com", "claude": "claude.ai", "whatsapp": "web.whatsapp.com",
         "prime video": "primevideo.com", "disney plus": "disneyplus.com", "spotify": "open.spotify.com",
         "bing": "bing.com", "yahoo": "yahoo.com", "google drive": "drive.google.com",
         "google maps": "maps.google.com", "stack overflow": "stackoverflow.com", "twitch": "twitch.tv"}
CANNOT = "I will not press that. Agreeing, paying, subscribing and signing in are yours to do."


class Item(NamedTuple):
    name: str
    x: int
    y: int
    width: int = 0
    height: int = 0
    kind: str = ""


def forbidden(item: Item) -> bool:
    """A consent, payment or sign-in control. A long link title that merely contains such a word is not one."""
    short = item.kind in {"Button", "SplitButton", "CheckBox"} or len(item.name) <= SHORT_NAME
    return short and bool(FORBIDDEN.search(item.name))


def reading_order(items):
    return sorted(items, key=lambda i: (i.y // ROW_BAND, i.x, i.y))


def is_browser(title: str) -> bool:
    return bool(BROWSER.search(title.replace("\u200b", "").strip()))


def _page_title(title: str) -> str:
    return BROWSER.sub("", title.replace("\u200b", "").strip()).casefold()


def _norm(text: str) -> str:
    return re.sub(r"\s+", " ", text.casefold().replace("\u2019", "'")).strip(" .,'\"")


def address(site: str) -> str:
    """The web address meant by a spoken site name: "netflix", "bbc dot co dot uk", "example.org"."""
    name = re.sub(r"\s*\bdot\b\s*", ".", _norm(site))
    name = re.sub(r"^(?:the|my) ", "", name)
    host = SITES.get(name) or name.replace(" ", "")
    if "." not in host:
        host += ".com"
    if not re.fullmatch(r"(?:[a-z0-9-]+\.)+[a-z]{2,}(?:/\S*)?", host):
        raise ValueError(f"I cannot make a web address from '{site}'")
    return host


class ScreenReader:
    """The real screen: the accessibility tree first, then OCR, then shapes found by sight."""

    def bounds(self, handle):
        from . import screenmap
        return screenmap.box(handle)

    def _elements(self, handle, title):
        from . import screenmap
        top = self.bounds(handle)[1] + (CHROME_PIXELS if is_browser(title) else 32)
        return [e for e in screenmap.read(handle) if e.y >= top and e.enabled]

    def _ocr(self, handle):
        from . import reading
        image, origin = reading._capture(handle)
        return reading, reading.recognise(reading._png(image)), origin

    def find(self, text, handle, title):
        from . import screenmap
        found = screenmap.find(text, handle, elements=self._elements(handle, title))
        if found:
            return [Item(e.name, e.x, e.y, e.width, e.height, e.kind) for e in found]
        reading, lines, (left, top) = self._ocr(handle)
        floor = self.bounds(handle)[1] + (CHROME_PIXELS if is_browser(title) else 0)
        return [Item(text, left + x, top + y) for x, y in reading.find_phrase(lines, text) if top + y >= floor]

    def items(self, handle, title):
        """Everything pressable in the content of the window, for "the second one" with nothing remembered."""
        from . import screenmap
        found = [Item(e.name, e.x, e.y, e.width, e.height, e.kind)
                 for e in screenmap._distinct(self._elements(handle, title))
                 if e.kind in screenmap.CLICKABLE or e.kind == "Image"]
        if len(found) >= 2:
            return found
        from . import sight_boxes
        floor = self.bounds(handle)[1] + (CHROME_PIXELS if is_browser(title) else 32)
        return [Item("" if name in {"box", "icon", "button"} else name, x, y)
                for x, y, name in sight_boxes.screen_controls(handle) if y >= floor]

    def at(self, x, y, handle, title):
        """What is under a point: the smallest named control there, else the line of text there."""
        inside = [e for e in self._elements(handle, title)
                  if abs(e.x - x) <= e.width // 2 and abs(e.y - y) <= e.height // 2 and e.name
                  and e.kind not in {"Window", "Pane", "Group", "List", "Other"}]
        if inside:
            e = min(inside, key=lambda e: e.width * e.height)
            return Item(e.name, e.x, e.y, e.width, e.height, e.kind)
        _, lines, (left, top) = self._ocr(handle)
        for words in lines:
            for word in words:
                if (-16 <= x - left - word["x"] <= word["w"] + 16) and (-12 <= y - top - word["y"] <= word["h"] + 12):
                    return Item(" ".join(w["text"] for w in words), x, y)
        return None

    def signature(self, handle, title):
        return title, frozenset(e.name for e in self._elements(handle, title) if e.name)


class Mouse:
    """The real pointer, which travels visibly to where it acts."""

    def position(self):
        from . import mouse
        here = mouse.mouse("position")
        return here["x"], here["y"]

    def move(self, x, y):
        from . import mouse
        mouse.mouse("move", f"{x},{y}")

    def click(self, x, y):
        from . import mouse
        mouse.mouse("click", f"{x},{y}")

    def wheel(self, direction, notches):
        import ctypes

        from . import pointing
        flag = pointing.WHEEL if direction in {"up", "down"} else pointing.HORIZONTAL_WHEEL
        amount = pointing.NOTCH if direction in {"up", "right"} else -pointing.NOTCH
        for _ in range(notches):
            ctypes.windll.user32.mouse_event(flag, 0, 0, ctypes.c_long(amount), 0)
            time.sleep(0.03)


class Keys:
    def press(self, handle, key):
        from . import desktop, focus
        focus.bring_to_front(handle)
        desktop.press_key(handle, key)

    def type(self, handle, text):
        from . import desktop, focus
        focus.bring_to_front(handle)
        desktop.type_unicode(handle, text)


class Windows:
    def target(self):
        from . import desktop
        return desktop.target_window()

    def list(self):
        from . import desktop
        return desktop.list_windows()

    def title(self, handle):
        from . import desktop
        return desktop._window_title(handle)

    def focus(self, handle):
        import ctypes

        from . import focus
        if ctypes.windll.user32.IsIconic(handle):
            focus.show(handle, "restore")
        focus.bring_to_front(handle)

    def open_app(self, name):
        from . import desktop
        desktop.open_app(name)


def _alike(item, first) -> bool:
    wide, high = abs(item.width - first.width), abs(item.height - first.height)
    return wide <= first.width // 5 and high <= first.height // 5


def like_group(items):
    """The things a person counts when they say "the second one": the biggest set of like-sized tiles.

    Posters, cards and thumbnails share a size and cover far more of the screen than menus and buttons do.
    """
    groups = []
    for item in items:
        for group in groups:
            if _alike(item, group[0]):
                group.append(item)
                break
        else:
            groups.append([item])
    sets = [g for g in groups if len(g) >= 2 and g[0].width * g[0].height >= BIG_AREA]
    return max(sets, key=lambda g: sum(i.width * i.height for i in g)) if sets else []


def main_group(items):
    """The like-sized tiles when there are any, else everything."""
    return like_group(items) or items


def countable(items):
    """What "the second one" may count: tiles, things all of one size, or a left-aligned column; else nothing.

    A page with only odd-sized buttons and menus has no list, and guessing there presses a menu button.
    """
    if group := like_group(items):
        return group
    if all(_alike(item, items[0]) for item in items):
        return items
    for first in items:
        column = [i for i in items if abs((i.x - i.width // 2) - (first.x - first.width // 2)) <= ROW_BAND // 2
                  and abs(i.height - first.height) <= first.height // 5]
        if len(column) >= 3:
            return column
    return []


def tile_of(item, row):
    """Which tile of the row was clicked: the one under the point, else the only one of that name."""
    for index, tile in enumerate(row):
        if abs(item.x - tile.x) <= tile.width // 2 and abs(item.y - tile.y) <= tile.height // 2:
            return index
    named = [index for index, tile in enumerate(row) if _norm(tile.name) == _norm(item.name)]
    return named[0] if len(named) == 1 else None


def same_tiles(row, items):
    """The row's tiles found again by name, where they are now; None when any of them is missing."""
    left, found = list(items), []
    for tile in row:
        named = [i for i in left if _norm(i.name) == _norm(tile.name)]
        if not named:
            return None
        best = min(named, key=lambda i: abs(i.width - tile.width) + abs(i.height - tile.height))
        left.remove(best)
        found.append(best)
    return found


def _result(say, verified=True):
    return {"say": say, "verified": verified}


def _no(say):
    return _result(say, False)


class Steering:
    def __init__(self, data_dir, *, screen=None, mouse=None, keys=None, windows=None, sleep=time.sleep, label=None,
                 clock=time.monotonic, edited=None):
        self.path = Path(data_dir) / "steering.json"
        self.clock, self._clicked = clock, 0.0
        self.edited = edited  # told when a shortcut removes text, so "delete that" cannot erase more than was typed
        self.label = label  # label([(x, y, name)], window) numbers the choices on screen
        self.screen, self.mouse = screen or ScreenReader(), mouse or Mouse()
        self.keys, self.windows, self.sleep = keys or Keys(), windows or Windows(), sleep
        self.direction, self.size = "", "normal"
        self.candidates: list[Item] = []
        self.chosen: int | None = None
        self.query = ""
        self.last: Item | None = None
        self.row: list[Item] = []  # the like tiles one of which the last click opened
        self.opened = ""  # the last title chosen, kept after playing it so that "the next one" still has a place
        self.row_index = 0
        self._window = 0
        self._seen = None  # what the page looked like when the choices were found
        self._before = None  # what it looked like just before the last click
        self._parked = None  # where Jarvis itself left the pointer

    # ---- helpers
    def _front(self):
        window = self.windows.target()
        return int(window["handle"]), window["title"]

    def _changed(self, signature, handle, title) -> bool:
        """Whether this is no longer the same page. Hover effects change a few names, not most of them."""
        if signature is None:
            return False
        now_title, now = self.screen.signature(handle, title)
        was_title, was = signature
        if now_title != was_title:
            return True
        return bool(now or was) and len(now & was) / len(now | was) < 0.5

    def _click(self, item: Item, handle: int, title: str, said: str = ""):
        if forbidden(item):
            return _no(CANNOT)
        if self.windows.target()["handle"] != handle:
            return _no("The window changed. Please say that again.")
        self._before = self.screen.signature(handle, title)
        self.mouse.click(item.x, item.y)
        self._clicked = self.clock()
        self.last, self._parked, self._window = item, (item.x, item.y), handle
        return _result(said or f"Clicked {item.name[:60] or 'it'}.")

    def _forget(self):
        self.candidates, self.chosen, self.query, self._seen = [], None, "", None
        self.row, self.row_index = [], 0

    def _offer(self, items, query, handle, title):
        self.candidates, self.chosen, self.query = reading_order(items), None, query
        self.row, self.row_index = [], 0
        self._window, self._seen = handle, self.screen.signature(handle, title)

    # ---- scrolling
    def scroll(self, direction: str = "", amount: str = ""):
        if direction == "stop":
            self.direction = ""
            return _result("Stopped.")
        if direction and direction not in {"up", "down", "left", "right"}:
            return _no("Scroll up, down, left or right.")
        direction = direction or self.direction
        if not direction:
            return _no("Which way? Say scroll up or scroll down.")
        size = self.size if amount == "same" else amount or "normal"
        if size not in NOTCHES:
            return _no("Scroll a little, normally or a lot.")
        handle, _ = self._front()
        left, top, right, bottom = self.screen.bounds(handle)
        x, y = self.mouse.position()
        if not (left < x < right and top + CHROME_PIXELS < y < bottom - 40):
            self._parked = ((left + right) // 2, (top + bottom) // 2)
            self.mouse.move(*self._parked)
        self.mouse.wheel(direction, NOTCHES[size])
        self._forget()  # the choices are no longer where they were seen
        self.direction, self.size = direction, size
        said = f"Scrolled {direction}{' a little' if size == 'small' else ' a lot' if size == 'big' else ''}."
        return {**_result(said), "direction": direction, "notches": NOTCHES[size]}

    def undo_step(self, args, result):
        """Scrolling back the same distance, as far as the page allows."""
        if not (isinstance(result, dict) and result.get("notches")):
            return None
        back = {"up": "down", "down": "up", "left": "right", "right": "left"}[result["direction"]]
        return (f"the scroll {result['direction']} (as far as the page allows)",
                lambda: self.mouse.wheel(back, result["notches"]) or False)

    # ---- clicking by words
    def click(self, text: str, tab: bool = False):
        wanted = _norm(text)
        if not wanted:
            return _no("What should I click?")
        if FORBIDDEN.search(wanted) and len(wanted) <= SHORT_NAME:
            return _no(CANNOT)
        handle, title = self._front()
        found = self.screen.find(wanted, handle, title)
        found = [i for i in found if _norm(i.name) == wanted] or found
        if tab:
            found = [i for i in found if i.kind in {"TabItem", "Hyperlink", "Button", "MenuItem"}] or found
        allowed = [i for i in found if not forbidden(i)]
        if not allowed:
            self._forget()
            return _no(CANNOT if found else f"I cannot see '{wanted}' here.")
        self._offer(allowed, wanted, handle, title)
        if len(allowed) > 1:
            if self.label:  # same order as "the first one", so the number seen is the number to say
                self.label([(i.x, i.y, i.name or i.kind) for i in self.candidates], handle)
                return _no(f"I see {len(allowed)} '{wanted}' and have numbered them. Say the first one or the second.")
            return _no(f"I see {len(allowed)} '{wanted}'. Say the first one, the second one, or the right one.")
        self.chosen = 0
        row = reading_order(like_group([i for i in self.screen.items(handle, title) if not forbidden(i)]))
        done = self._click(allowed[0], handle, title, f"Clicked {wanted}.")
        if done["verified"]:
            self.opened = allowed[0].name
            self._remember_row(row, allowed[0])
        return done

    def _remember_row(self, row, clicked: Item):
        """Kept only when every tile has a name, since names are all that can be checked after going back."""
        index = tile_of(clicked, row)
        if index is not None and all(_norm(tile.name) for tile in row):
            self.row, self.row_index = row, index

    def _from_row(self, which: str, handle: int, title: str):
        """Go back to the row the last click left, and choose from it where its tiles are now."""
        count = len(self.row)
        if which == "other":
            index = (self.row_index + 1) % count
        elif which in ORDINALS:
            if ORDINALS[which] >= count:
                return _no(f"There is no {which} one; I see {count}.")
            index = ORDINALS[which] % count
        else:
            index = None  # an edge is judged where the tiles are after going back
        self.keys.press(handle, "alt+left")
        self.sleep(SETTLE_SECONDS)
        handle, title = self._front()
        row = None
        if handle == self._window:
            row = same_tiles(self.row, [i for i in self.screen.items(handle, title) if not forbidden(i)])
        if row is None:
            self._forget()
            return _no("I went back, but the page is not as it was. Tell me again what to click.")
        self._offer(row, "", handle, title)
        if index is None:
            axis = (lambda i: i.x) if which in {"right", "left"} else (lambda i: i.y)
            index = self.candidates.index((max if which in {"right", "bottom"} else min)(self.candidates, key=axis))
        else:
            index = self.candidates.index(row[index])
        return self._choose(index, handle, title, self.candidates)

    def _choose(self, index: int, handle: int, title: str, row: list):
        done = self._click(self.candidates[index], handle, title)
        if done["verified"]:
            self.chosen, self.opened = index, self.candidates[index].name
            if row:
                self._remember_row(row, self.candidates[index])
        return done

    def _after_opened(self, items: list, handle: int, title: str):
        """The title after the one last opened, found by its name among what is listed now."""
        ordered = reading_order(items)
        names = [_norm(item.name) for item in ordered]
        wanted = _norm(self.opened)
        if not wanted or names.count(wanted) != 1 or len(names) < 2:
            return _no("I have no other choice remembered. Tell me what to click.")
        self._offer(ordered, "", handle, title)
        if like_group(items):
            self.row = list(self.candidates)
        return self._choose((names.index(wanted) + 1) % len(names), handle, title, self.row)

    def key(self, key: str):
        """One editing or navigation shortcut in the window in front."""
        if key not in SPOKEN_KEYS:
            return _no("I do not press that one this way.")
        handle, _ = self._front()
        self.keys.press(handle, key)
        if self.edited and key == "ctrl+backspace":
            self.edited()
        return _result(SPOKEN_KEYS[key])

    # ---- follow-ups
    def pick(self, which: str, correction: bool = False):
        if which not in ORDINALS and which not in EDGES and which != "other":
            return _no("Say first, second, third, last, right, left, top, bottom or other.")
        handle, title = self._front()
        if self.candidates and handle != self._window:
            self._forget()
        again = correction or which == "other"
        # "Other" after choosing by number is left to the correction below; a click by words has only the row to go on.
        if self.row and self.chosen is not None and (self.query or not again) and self._changed(self._before, handle,
                                                                                               title):
            # A page with tiles of its own (a genre opened from a row of genres) is what "the second one" counts.
            fresh = not again and like_group([i for i in self.screen.items(handle, title) if not forbidden(i)])
            if fresh:  # a menu of big buttons is not a new row of posters
                tile = self.row[0]
                fresh = fresh if fresh[0].width * fresh[0].height * 2 >= tile.width * tile.height else []
            if not fresh and is_browser(title) and self.clock() - self._clicked <= BACK_SECONDS:
                return self._from_row(which, handle, title)
            if not again:
                self._forget()
        if (correction or which == "other") and self.chosen is not None and self._changed(self._before, handle, title):
            if not is_browser(title):
                return _no("The screen changed and I cannot go back here. Go back, then tell me again.")
            if self.clock() - self._clicked > BACK_SECONDS:
                self._forget()
                return _no("That click was a while ago, so I will not go back. Say what to click.")
            self.keys.press(handle, "alt+left")
            self.sleep(SETTLE_SECONDS)
            handle, title = self._front()
            if self.query:  # positions can move after going back, so look again
                again = reading_order([i for i in self.screen.find(self.query, handle, title) if not forbidden(i)])
                if len(again) != len(self.candidates):
                    self._forget()
                    return _no("I went back, but the page is not as it was. Tell me again what to click.")
                self.candidates = again
            elif self.candidates and self._changed(self._seen, handle, title):
                self._forget()
                return _no("I went back, but the page is not as it was. Tell me again what to click.")
        elif self.candidates and self._changed(self._seen, handle, title):
            self._forget()
        if len(self.candidates) == 1 and which != "first":
            self._forget()  # "the second one" after a single click counts what is on the screen instead
            which = "second" if which == "other" else which
        if not self.candidates:
            items = [i for i in self.screen.items(handle, title) if not forbidden(i)]
            if which == "other":
                return self._after_opened(countable(items) if items else [], handle, title)
            if not items:
                return _no("I see nothing to click there.")
            items = countable(items)
            if not items:
                return _no("I see no list here. Say what to click, or show numbers.")
            self._offer(items, "", handle, title)
            if like_group(items):
                self.row = list(self.candidates)
        count = len(self.candidates)
        if which == "other":
            if count < 2:
                return _no("There is no other one.")
            if self.chosen is None:
                return _no(f"I have not picked one yet. Say first to {count}, right or left.")
            index = (self.chosen + 1) % count
        elif which in EDGES:
            axis = (lambda i: i.x) if which in {"right", "left"} else (lambda i: i.y)
            best = (max if which in {"right", "bottom"} else min)(self.candidates, key=axis)
            index = self.candidates.index(best)
        else:
            index = ORDINALS[which]
            if index >= count:
                return _no(f"There is no {which} one; I see {count}.")
            index %= count
        return self._choose(index, handle, title, self.row)

    def this(self, play: bool = False, correction: bool = False):
        """Click what the pointer is on; for "play this", a button labelled Play when the pointer is on nothing."""
        handle, title = self._front()
        left, top, right, bottom = self.screen.bounds(handle)
        x, y = self.mouse.position()
        unmoved = self._parked is not None and abs(x - self._parked[0]) <= 3 and abs(y - self._parked[1]) <= 3
        if correction and unmoved:
            return _no("Put the mouse pointer on the one you mean, then say this one.")
        item = None
        stale = play and unmoved  # the pointer only sits where Jarvis left it; the person did not aim it
        if left <= x < right and top <= y < bottom and not stale:
            item = self.screen.at(x, y, handle, title)
            if not item and not play and not unmoved:
                item = Item("", x, y)  # a picture with no name: the person aimed at it, so click there
        if item:
            done = self._click(item._replace(x=x, y=y), handle, title)
        elif play:
            buttons = [i for i in self.screen.find("play", handle, title)
                       if _norm(i.name) in {"play", "resume", "play now"} or _norm(i.name).startswith("play ")]
            exact = [i for i in buttons if _norm(i.name) == "play"] or buttons
            if len(exact) != 1:
                return _no("Put the mouse on the one to play, then say play this.")
            done = self._click(exact[0], handle, title, "Playing.")
        else:
            return _no("Put the mouse pointer on the thing you mean, then say this one.")
        if done["verified"]:
            self._forget()
        return done

    # ---- profiles
    def _saved(self) -> str:
        try:
            return str(json.loads(self.path.read_text(encoding="utf-8")).get("profile", ""))
        except (OSError, ValueError, AttributeError):
            return ""

    def remember_profile(self, name: str):
        name = name.strip(" .'\"")
        if not name:
            return _no("What is your profile called?")
        self.path.parent.mkdir(parents=True, exist_ok=True)
        self.path.write_text(json.dumps({"profile": name}), encoding="utf-8")
        return _result(f"I will remember that your profile is {name}.")

    def profile(self, name: str = ""):
        name = name.strip() or self._saved()
        if not name:
            return _no("I do not know your profile yet. Say 'my profile is' and the name.")
        return self.click(name)

    # ---- browser and windows
    def type_url(self, site: str):
        try:
            url = address(site)
        except ValueError as error:
            return _no(str(error))
        handle, title = self._front()
        if is_browser(title):
            self.keys.press(handle, "ctrl+l")
        self.keys.type(handle, url)
        self._forget()  # another page is on its way
        return _result(f"Typed {url}.")

    def _sender(self, handle: int, title: str):
        """The one Send button on screen, or the key that sends in this kind of window."""
        buttons = [i for i in self.screen.find("send", handle, title)
                   if not forbidden(i) and _norm(i.name) in SEND_NAMES]
        if len(buttons) > 1:
            return None, "I see more than one Send button."
        if buttons:
            return buttons[0], ""
        if CHATS.search(title):
            return "enter", ""
        if is_browser(title) or MAIL.search(title):
            return "ctrl+enter", ""
        return None, "I do not see how to send here."

    def send(self):
        """Send what is written in the window in front. The agent has already read it back and heard a yes."""
        handle, title = self._front()
        how, problem = self._sender(handle, title)
        if how is None:
            return _no(problem)
        if isinstance(how, Item):
            return self._click(how, handle, title, "Sent.")
        self.keys.press(handle, how)
        return _result("Sent.")

    def reply(self, text: str):
        """Open a reply if the window has a Reply button, type the words into it, and leave sending to the person."""
        handle, title = self._front()
        if not text.strip():
            return _no("What should the reply say?")
        buttons = [i for i in self.screen.find("reply", handle, title) if not forbidden(i)
                   and _norm(i.name) == "reply"]
        if len(buttons) > 1:
            return _no("I see more than one Reply button. Say which message, or click it yourself.")
        if buttons:
            done = self._click(buttons[0], handle, title, "Opened the reply.")
            if not done["verified"]:
                return done
            self.sleep(SETTLE_SECONDS)
        elif not CHATS.search(title):
            return _no("I do not see a Reply button here.")
        self.keys.type(handle, text.strip())
        return {**_result("Drafted a reply."), "await_send": True}

    def enter(self, browser: bool = False):
        handle, title = self._front()
        if browser and not is_browser(title):
            handle = next((w["handle"] for w in self.windows.list() if is_browser(w["title"])), 0)
            if not handle:
                return _no("No browser is open.")
            self.windows.focus(handle)
        self.keys.press(handle, "enter")
        self._forget()
        return _result("Pressed enter.")

    def tab(self, name: str, mine: bool = False):
        """Go to the tab called ``name``: a tab in the page unless it is "my" tab, else a browser tab."""
        wanted = _norm(name)
        if not wanted:
            return _no("Which tab?")
        if not mine:
            handle, title = self._front()
            if self.screen.find(wanted, handle, title):
                return self.click(wanted, tab=True)

        def matches(title):
            page = _page_title(title)
            return wanted in page or wanted.replace(" ", "") in page.replace(" ", "")

        browsers = [w for w in self.windows.list() if is_browser(w["title"])]
        for window in browsers:
            if matches(window["title"]):
                self.windows.focus(window["handle"])
                self._forget()
                return _result(f"Switched to {wanted}.")
        presses = 0
        for window in browsers:
            handle = window["handle"]
            self.windows.focus(handle)
            start = self.windows.title(handle)
            while presses < MAX_TABS:
                self.keys.press(handle, "ctrl+tab")
                presses += 1
                now = self.windows.title(handle)
                if matches(now):
                    self._forget()
                    return _result(f"Switched to the {wanted} tab.")
                if now == start:
                    break
        return _no(f"The {wanted} tab is not open.")

    def window(self, name: str):
        """Back to a program already open ("our notepad"); it is opened only when no window of it exists."""
        wanted = _norm(name)
        if not wanted:
            return _no("Which program?")
        for window in self.windows.list():  # front to back: the most recently used one
            title = window["title"].replace("\u200b", "").casefold()
            ours = title == "jarvis" or title.startswith("jarvis ") and " - " not in title
            if wanted in title and not ours:
                self.windows.focus(window["handle"])
                self._forget()
                return _result(f"Back to {wanted}.")
        try:
            self.windows.open_app(wanted)
        except (ValueError, RuntimeError, OSError):
            return _no(f"{wanted} is not open. Say open {wanted}.")
        return _result(f"{wanted} was not open, so I opened it.")

    def tools(self):
        text, flag = "string", "boolean"
        return {
            "steer_scroll": Tool("Scroll the front window with the wheel. direction: up, down, left, right, stop or "
                                 "empty for the last one. amount: small, normal, big or same.", self.scroll,
                                 {"direction": text, "amount": text}),
            "steer_click": Tool("Click what carries these words in the front window.", self.click,
                                {"text": text, "tab": flag}, ("text",)),
            "steer_pick": Tool("Choose among the last matches: first..fifth, last, right, left, top, bottom, other.",
                               self.pick, {"which": text, "correction": flag}, ("which",)),
            "steer_key": Tool("Press one editing or navigation shortcut: ctrl+backspace, alt+up, ctrl+home, ctrl+end.",
                              self.key, {"key": text}),
            "steer_this": Tool("Click what is under the mouse pointer (play=true: or the Play button).", self.this,
                               {"play": flag, "correction": flag}),
            "steer_profile": Tool("Select a profile by name; empty selects the user's own.", self.profile,
                                  {"name": text}),
            "steer_remember_profile": Tool("Remember the name of the user's profile.", self.remember_profile,
                                           {"name": text}, ("name",)),
            "steer_type_url": Tool("Type a site's web address into the front browser.", self.type_url,
                                   {"site": text}, ("site",)),
            "steer_send": Tool("Send the message or form in front: its Send button, or Enter or Ctrl+Enter.",
                               self.send, {}),
            "steer_reply": Tool("Open a reply to the message in front and type these words, without sending.",
                                self.reply, {"text": text}, ("text",)),
            "steer_enter": Tool("Press Enter; browser=true makes sure a browser gets it.", self.enter,
                                {"browser": flag}),
            "steer_tab": Tool("Go to a tab by name; mine=true means a browser tab.", self.tab,
                              {"name": text, "mine": flag}, ("name",)),
            "steer_window": Tool("Go back to an already open program.", self.window, {"name": text}, ("name",)),
        }


ACTIONS = frozenset({"steer_send", "steer_reply", "steer_key", "steer_scroll", "steer_click", "steer_pick",
                     "steer_this", "steer_profile",
                     "steer_type_url", "steer_enter", "steer_tab", "steer_window"})
