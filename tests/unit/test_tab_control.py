import unittest

from jarvis.agent.commands import match_command, match_window_command
from jarvis.agent.skill_commands import match_skills
from jarvis.tools.tab_control import Tab, TabControl


class Browser:
    """A tab strip that closes tabs when asked."""

    def __init__(self, names, current=0, stuck=()):
        self.names, self.current, self.stuck = list(names), current, set(stuck)
        self.keys = []

    def tabs(self, handle):
        return [Tab(n, 100 + 100 * i, 10, i == self.current) for i, n in enumerate(self.names)]

    def press(self, key):
        self.keys.append(key)
        if key == "ctrl+9":
            self.current = len(self.names) - 1
        elif key == "ctrl+1":
            self.current = 0
        elif key == "ctrl+w" and len(self.names) > 1:
            del self.names[self.current]
            self.current = min(self.current, len(self.names) - 1)

    def middle(self, x, y):
        index = (x - 100) // 100
        if self.names[index] not in self.stuck:
            del self.names[index]
            if index < self.current:
                self.current -= 1


def control(browser, title="Films - Google Chrome"):
    return TabControl(target=lambda: {"handle": 7, "title": title}, tabs=browser.tabs, middle=browser.middle,
                      key=browser.press, sleep=lambda s: None)


class TabControlTests(unittest.TestCase):
    def test_closes_the_last_tabs_and_checks_the_count(self):
        browser = Browser("abcde", current=1)
        result = control(browser).close_tabs("last", 3)
        self.assertEqual((browser.names, result["verified"]), (["a", "b"], True))

    def test_never_closes_the_only_tab_left(self):
        browser = Browser("abc")
        control(browser).close_tabs("last", 9)
        self.assertEqual(browser.names, ["a"])
        self.assertFalse(control(Browser("a")).close_tabs("last", 1)["verified"])

    def test_closes_all_the_others_and_keeps_the_open_one(self):
        browser = Browser("abcde", current=2)
        result = control(browser).close_tabs("others")
        self.assertEqual(browser.names, ["c"])
        self.assertIn("4", result["say"])

    def test_stops_when_a_tab_will_not_close(self):
        browser = Browser("abcd", current=0, stuck="d")
        result = control(browser).close_tabs("others")
        self.assertFalse(result["verified"])
        self.assertIn("did not close", result["say"])

    def test_refuses_outside_a_browser(self):
        with self.assertRaises(ValueError):
            control(Browser("ab"), "Notes - Notepad").close_tabs("last", 1)

    def test_spoken_phrases(self):
        for said, expected in (("close the last three tabs", ("close_tabs", {"which": "last", "count": 3})),
                               ("close the last tab", ("close_tabs", {"which": "last", "count": 1})),
                               ("close all the other tabs", ("close_tabs", {"which": "others"})),
                               ("close everything but this tab", ("close_tabs", {"which": "others"})),
                               ("pin this window on top", ("window_pin", {"on": True})),
                               ("keep this on top", ("window_pin", {"on": True})),
                               ("unpin this window", ("window_pin", {"on": False}))):
            with self.subTest(said=said):
                call = match_skills(said)
                self.assertEqual((call.name, call.arguments), expected)
        self.assertEqual(match_command("split the screen between chrome and notepad").arguments,
                         {"first": "chrome", "second": "notepad"})
        self.assertEqual(match_window_command("close tab", 1).name, "press_key")


if __name__ == "__main__":
    unittest.main()
