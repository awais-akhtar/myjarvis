import tempfile
import unittest

from jarvis.agent.steering_commands import match_steering
from jarvis.tools.steering import ACTIONS, Item, Steering, address, forbidden

CHROME = "Netflix - Google Chrome"


class Fake:
    """Screen, mouse, keyboard and windows in one; nothing real is touched."""

    def __init__(self):
        self.windows_open = [{"handle": 1, "title": CHROME}]
        self.tabs = {}
        self.found, self.shown, self.under = {}, [], None
        self.page, self.pointer, self.log = {"a", "b"}, (500, 500), []

    def target(self):
        return self.windows_open[0]

    def list(self):
        return self.windows_open

    def title(self, handle):
        return next(w["title"] for w in self.windows_open if w["handle"] == handle)

    def focus(self, handle):
        self.windows_open.sort(key=lambda w: w["handle"] != handle)
        self.log.append(("focus", handle))

    def open_app(self, name):
        self.log.append(("open", name))

    def bounds(self, handle):
        return 0, 0, 1000, 800

    def find(self, text, handle, title):
        return self.found.get(text, [])

    def items(self, handle, title):
        return self.shown

    def at(self, x, y, handle, title):
        return self.under

    def signature(self, handle, title):
        return title, frozenset(self.page)

    def position(self):
        return self.pointer

    def move(self, x, y):
        self.pointer = (x, y)

    def click(self, x, y):
        self.pointer = (x, y)
        self.log.append(("click", x, y))

    def wheel(self, direction, notches):
        self.log.append(("wheel", direction, notches))

    def press(self, handle, key):
        self.log.append(("key", key))
        if key == "ctrl+tab" and self.tabs:
            titles = self.tabs[handle]
            window = next(w for w in self.windows_open if w["handle"] == handle)
            window["title"] = titles[(titles.index(window["title"]) + 1) % len(titles)]

    def type(self, handle, text):
        self.log.append(("type", text))


PHRASES = [
    ("scroll down", "steer_scroll", {"direction": "down", "amount": "normal"}),
    ("Okay, not so fast, just a little bit scroll down.", "steer_scroll", {"direction": "down", "amount": "small"}),
    ("a bit more", "steer_scroll", {"direction": "", "amount": "small"}),
    ("up a bit", "steer_scroll", {"direction": "up", "amount": "small"}),
    ("more", "steer_scroll", {"direction": "", "amount": "same"}),
    ("scroll down a lot", "steer_scroll", {"direction": "down", "amount": "big"}),
    ("stop scrolling", "steer_scroll", {"direction": "stop"}),
    ("oh, the second one", "steer_pick", {"which": "second", "correction": False}),
    ("Right, the right side one", "steer_pick", {"which": "right", "correction": False}),
    ("no, the other one", "steer_pick", {"which": "other", "correction": True}),
    ("No, this one.", "steer_this", {"play": False, "correction": True}),
    ("okay, play this movie", "steer_this", {"play": True, "correction": False}),
    ("click on this movie", "steer_this", {"play": False, "correction": False}),
    ("select my profile", "steer_profile", {"name": ""}),
    ("select profile Sam", "steer_profile", {"name": "Sam"}),
    ("my profile is Sam", "steer_remember_profile", {"name": "Sam"}),
    ("type netflix url", "steer_type_url", {"site": "netflix"}),
    ("and then search it", "steer_enter", {"browser": True}),
    ("press enter", "steer_enter", {"browser": False}),
    ("go in movies tab", "steer_click", {"text": "movies", "tab": True}),
    ("open my netflix tab", "steer_tab", {"name": "netflix", "mine": True}),
    ("switch to youtube tab", "steer_tab", {"name": "youtube", "mine": False}),
    ("open our notepad", "steer_window", {"name": "notepad"}),
    ("back to notepad", "steer_window", {"name": "notepad"}),
    ("select the movie genre, like a horror", "steer_click", {"text": "horror"}),
    ("play Stranger Things", "steer_click", {"text": "Stranger Things"}),
]

OLDER = [
    "click OK", "open chrome", "open downloads", "go back", "scroll until price", "scroll to top", "select all",
    "show numbers", "click number 3", "open youtube", "stop", "open a new tab", 
         "open up a new tab", "open another new tab", "switch to the next tab",
    "go to tab 3", "play", "play music", "play lofi on youtube", "select the last line", "search cats",
    "go back to sleep", "back to work", "come back to me", "back in a minute", "go back in time",
    "go to the downloads folder", "back to the folder", "type hello world", "click", "okay good",
]


class SteeringTests(unittest.TestCase):
    def setUp(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.folder, fake = folder.name, Fake()
        self.rig = (Steering(folder.name, screen=fake, mouse=fake, keys=fake, windows=fake, sleep=lambda _: None), fake)

    def test_scroll_memory(self):
        steering, fake = self.rig
        assert not steering.scroll("", "same")["verified"]
        steering.scroll("down")
        steering.scroll("down", "small")
        steering.scroll("", "same")
        steering.scroll("up", "big")
        assert [e[1:] for e in fake.log] == [("down", 4), ("down", 1), ("down", 1), ("up", 12)]
        assert fake.pointer == (500, 500)  # already over the window, so it is not moved

    def test_click_and_follow_ups(self):
        steering, fake = self.rig
        fake.found["horror"] = [Item("Horror", 600, 300), Item("Horror", 100, 300), Item("Horror nights", 5, 500)]
        assert "2 'horror'" in steering.click("horror")["say"]
        assert not fake.log
        steering.pick("right")
        assert fake.log[-1] == ("click", 600, 300)
        steering.pick("other", correction=True)  # same page: no going back
        assert fake.log[-1] == ("click", 100, 300) and ("key", "alt+left") not in fake.log
        fake.page = {"x", "y"}  # the click opened another page
        fake.found["horror"] = [Item("Horror", 100, 310), Item("Horror", 600, 310)]
        steering.pick("other", correction=True)
        assert fake.log[-2:] == [("key", "alt+left"), ("click", 600, 310)]

    def test_scrolling_forgets_where_the_choices_were(self):
        steering, fake = self.rig
        fake.found["horror"] = [Item("Horror", 100, 300), Item("Horror", 600, 300)]
        steering.click("horror")
        steering.scroll("down")
        fake.shown = [Item("A", 100, 700, 200, 100), Item("B", 400, 700, 200, 100)]
        steering.pick("second")
        assert fake.log[-1] == ("click", 400, 700)

    def test_old_positions_are_not_clicked_on_a_new_page(self):
        steering, fake = self.rig
        fake.shown = [Item("A", 100, 200, 200, 100), Item("B", 400, 200, 200, 100)]
        steering.pick("first")
        fake.page = {"x", "y"}
        fake.shown = [Item("C", 100, 500, 200, 100), Item("D", 400, 500, 200, 100)]
        steering.pick("second")
        assert fake.log[-1] == ("click", 400, 500)
        fake.page = {"p", "q"}  # going back does not bring the old page back
        assert not steering.pick("other", correction=True)["verified"]
        assert fake.log[-1] == ("key", "alt+left")

    def test_no_going_back_long_after_the_click(self):
        steering, fake = self.rig
        now = [0.0]
        steering.clock = lambda: now[0]
        fake.shown = [Item("A", 100, 200, 200, 100), Item("B", 400, 200, 200, 100)]
        steering.pick("first")
        fake.page, now[0] = {"x", "y"}, 600.0
        assert not steering.pick("other", correction=True)["verified"]
        assert ("key", "alt+left") not in fake.log

    def _opened_a_poster(self):
        steering, fake = self.rig
        menu = [Item(name, 100 * n, 100, 90, 40, "Button") for n, name in enumerate(("Home", "Movies"), 1)]
        posters = [Item(name, x, 400, 200, 300, "Hyperlink")
                   for name, x in (("Night Visitor", 150), ("Dark House", 400), ("The Well", 650))]
        fake.shown = menu + posters
        fake.found["night visitor"] = [Item("Night Visitor", 150, 520, 120, 20, "Text")]  # the caption in the card
        steering.click("night visitor")
        fake.page = {"Home", "Movies", "Play"}
        fake.shown = menu + [Item("Play", 300, 300, 120, 40, "Button")]
        return steering, fake, menu, posters

    def _back_restores(self, fake, shown):
        def press(handle, key):
            fake.log.append(("key", key))
            fake.page, fake.shown = {"a", "b"}, shown
            fake.windows_open[0]["title"] = "Films again - Google Chrome"

        fake.press = press

    def test_ordinal_after_opening_one_of_a_row_goes_back_first(self):
        steering, fake, menu, posters = self._opened_a_poster()
        self._back_restores(fake, menu + [p._replace(y=450) for p in posters])
        steering.pick("second")
        assert fake.log[-2:] == [("key", "alt+left"), ("click", 400, 450)]
        fake.page = {"x", "y"}
        fake.shown = menu
        self._back_restores(fake, menu + posters)
        steering.pick("right")  # the row is still remembered
        assert fake.log[-2:] == [("key", "alt+left"), ("click", 650, 400)]

    def test_nothing_is_clicked_when_going_back_shows_other_tiles(self):
        steering, fake, menu, posters = self._opened_a_poster()
        self._back_restores(fake, menu + posters[:2])
        assert not steering.pick("second")["verified"]
        assert fake.log[-1] == ("key", "alt+left")

    def test_other_after_opening_a_poster_takes_the_next_poster(self):
        steering, fake, menu, posters = self._opened_a_poster()
        self._back_restores(fake, menu + posters)
        steering.pick("other", correction=True)
        assert fake.log[-2:] == [("key", "alt+left"), ("click", 400, 400)]

    def test_a_new_row_on_the_opened_page_is_what_gets_counted(self):
        steering, fake, menu, _ = self._opened_a_poster()
        fake.shown = menu + [Item("Film A", 150, 500, 200, 300), Item("Film B", 400, 500, 200, 300)]
        steering.pick("second")
        assert fake.log[-1] == ("click", 400, 500) and ("key", "alt+left") not in fake.log

    def test_row_is_not_gone_back_to_late_or_outside_a_browser(self):
        for title, later in ((CHROME, 600.0), ("Films", 0.0)):
            self.setUp()
            now = [0.0]
            self.rig[0].clock = lambda now=now: now[0]
            steering, fake, _, _ = self._opened_a_poster()
            now[0] = later
            fake.windows_open[0]["title"] = title
            assert not steering.pick("second")["verified"]
            assert [e[0] for e in fake.log] == ["click"]

    def test_a_page_without_a_list_is_not_counted(self):
        steering, fake = self.rig
        sizes = (("Movies", 100, 90, 40), ("Watch the trailer", 500, 220, 50), ("Back", 40, 40, 30))
        fake.shown = [Item(name, x, 3 * x, width, height, "Button") for name, x, width, height in sizes]
        assert "no list" in steering.pick("second")["say"]
        assert not fake.log

    def test_more_consent_and_payment_buttons(self):
        for name in ("Authorize", "Donate", "Upgrade now", "Start free trial", "Continue with Google"):
            assert forbidden(Item(name, 0, 0, kind="Button")), name

    def test_second_one_without_candidates_uses_screen(self):
        steering, fake = self.rig
        fake.shown = [Item("", 700, 200, 200, 100), Item("tiny", 5, 200, 10, 10), Item("", 300, 200, 200, 100),
                      Item("Subscribe", 100, 100, 200, 100, "Button")]
        steering.pick("second")
        assert fake.log == [("click", 700, 200)]
        assert not steering.pick("fifth")["verified"]

    def test_forbidden_buttons_are_never_pressed(self):
        steering, fake = self.rig
        fake.found["premium"] = [Item("Buy Premium", 1, 1, kind="Button")]
        assert not steering.click("premium")["verified"]
        assert not steering.click("sign in")["verified"]
        fake.under = Item("Accept all", 500, 500, kind="Button")
        assert not steering.this()["verified"]
        assert not fake.log
        assert not forbidden(Item("How to install Python on Windows, the complete guide", 0, 0, kind="Hyperlink"))

    def test_this_and_play(self):
        steering, fake = self.rig
        assert not steering.this(play=True)["verified"]
        fake.under = Item("Dune", 480, 480)
        steering.this()
        assert fake.log == [("click", 500, 500)]
        assert not steering.this(correction=True)["verified"]  # the pointer has not been moved
        fake.found["play"] = [Item("Play", 50, 60)]
        steering.this(play=True)
        assert fake.log[-1] == ("click", 50, 60)

    def test_profile_is_remembered(self):
        steering, fake = self.rig
        tmp_path = self.folder
        assert not steering.profile()["verified"]
        steering.remember_profile("Sam")
        fake.found["sam"] = [Item("Sam", 9, 9)]
        again = Steering(tmp_path, screen=fake, mouse=fake, keys=fake, windows=fake)
        assert again.profile()["verified"]

    def test_url_and_enter(self):
        steering, fake = self.rig
        steering.type_url("netflix")
        assert fake.log == [("key", "ctrl+l"), ("type", "netflix.com")]
        assert address("bbc dot co dot uk") == "bbc.co.uk"
        fake.windows_open.insert(0, {"handle": 2, "title": "Untitled - Notepad"})
        steering.enter(browser=True)
        assert fake.log[-2:] == [("focus", 1), ("key", "enter")]

    def test_tabs_and_windows(self):
        steering, fake = self.rig
        titles = ["Mail - Google Chrome", "Docs - Google Chrome", CHROME]
        fake.windows_open = [{"handle": 1, "title": titles[0]}, {"handle": 2, "title": "Untitled - Notepad"}]
        fake.tabs = {1: titles}
        assert steering.tab("netflix", mine=True)["verified"]
        assert fake.log.count(("key", "ctrl+tab")) == 2
        assert not steering.tab("hulu", mine=True)["verified"]
        assert fake.log.count(("key", "ctrl+tab")) == 5  # once round, then stop
        assert not steering.tab("google", mine=True)["verified"]  # the browser's own name is not a tab
        steering.window("notepad")
        assert fake.log[-1] == ("focus", 2)
        steering.window("paint")
        assert fake.log[-1] == ("open", "paint")

    def test_tools(self):
        tools = self.rig[0].tools()
        assert set(tools) >= ACTIONS
        for name, tool in tools.items():
            tool.schema(name)
            assert tool.approval is False
        tools["steer_scroll"].validate({"direction": "down", "amount": "small"})

    def test_phrases(self):
        for said, tool, arguments in PHRASES:
            with self.subTest(said):
                call = match_steering(said)
                self.assertIsNotNone(call)
                self.assertEqual((call.name, call.arguments), (tool, arguments))

    def test_older_commands_are_left_alone(self):
        for said in OLDER:
            with self.subTest(said):
                self.assertIsNone(match_steering(said))
