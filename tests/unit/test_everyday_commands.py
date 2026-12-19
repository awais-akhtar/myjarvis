"""Spoken phrasing, everyday window commands and targeting of the window in front."""
import unittest
from datetime import datetime
from unittest.mock import MagicMock, patch

from jarvis.agent.commands import match_command, match_window_command, strip_address
from jarvis.agent.loop import Agent
from jarvis.agent.personal import handle_personal
from jarvis.tools.desktop import open_url


class PhrasingTests(unittest.TestCase):
    def test_wake_word_and_politeness_are_removed(self):
        for spoken, plain in {"Jarvis, can you please open Notepad?": "open Notepad",
                              "hey jarvis click Save please": "click Save",
                              "Could you minimize this": "minimize this",
                              "open Notepad": "open Notepad",
                              "type 'please'": "type 'please'",
                              "can you explain tabs?": "can you explain tabs"}.items():
            with self.subTest(spoken):
                self.assertEqual(strip_address(spoken).rstrip("?"), plain)

    def test_everyday_commands(self):
        cases = {
            "scroll down": ("press_key", {"key": "pagedown"}),
            "select all": ("press_key", {"key": "ctrl+a"}),
            "paste it": ("press_key", {"key": "ctrl+v"}),
            "press ctrl+f": ("press_key", {"key": "ctrl+f"}),
            "type hello there": ("input_action", {"action": "type", "text": "hello there"}),
            "type 'quoted'": ("input_action", {"action": "type", "text": "quoted"}),
            "minimize this window": ("window_action", {"action": "minimize"}),
            "maximize": ("window_action", {"action": "maximize"}),
            "close this window": ("window_action", {"action": "close"}),
            "click the Save button": ("control_action", {"action": "invoke", "name": "Save"}),
            "click on File": ("control_action", {"action": "invoke", "name": "File"}),
        }
        for text, (tool, arguments) in cases.items():
            with self.subTest(text):
                call = match_window_command(text, 7)
                self.assertEqual((call.name, call.arguments), (tool, {"handle": 7, **arguments}))


class MoreCommandTests(unittest.TestCase):
    def test_browser_and_volume_commands(self):
        cases = {
            "new tab": ("press_key", {"handle": 7, "key": "ctrl+t"}),
            "go back": ("press_key", {"handle": 7, "key": "alt+left"}),
            "zoom in": ("press_key", {"handle": 7, "key": "ctrl+plus"}),
            "save this": ("press_key", {"handle": 7, "key": "ctrl+s"}),
            "press f5": ("press_key", {"handle": 7, "key": "f5"}),
        }
        for text, (tool, arguments) in cases.items():
            with self.subTest(text):
                call = match_window_command(text, 7)
                self.assertEqual((call.name, call.arguments), (tool, arguments))
        self.assertEqual(match_command("turn the volume up").arguments, {"key": "volumeup"})
        self.assertEqual(match_command("quieter").arguments, {"key": "volumedown"})

    def test_search_and_websites_open_in_the_users_browser(self):
        self.assertEqual(match_command("search for cheap flights").arguments,
                         {"url": "https://duckduckgo.com/?q=cheap+flights"})
        self.assertEqual(match_command("go to github.com/anthropics").arguments,
                         {"url": "https://github.com/anthropics"})

    def test_a_search_that_names_an_output_file_is_left_for_the_workflow(self):
        self.assertIsNone(match_command("search the internet for pasta recipes and store the results in pasta.txt"))

    def test_only_web_addresses_open_in_the_browser(self):
        with patch("os.startfile", create=True) as start, patch("jarvis.tools.desktop._windows"):
            for url in ("file:///C:/Windows/notepad.exe", "ftp://x.org", "https://user:pw@x.org", "notepad"):
                with self.subTest(url), self.assertRaises(ValueError):
                    open_url(url)
            open_url("https://example.com")
        start.assert_called_once_with("https://example.com")

    def test_time_and_date_are_answered_without_the_model(self):
        now = datetime(2026, 12, 17, 9, 5).astimezone()
        self.assertEqual(handle_personal("What time is it?", None, now), "It is 09:05.")
        self.assertEqual(handle_personal("what day is it", None, now), "Today is Thursday, 17 December 2026.")


class TargetingTests(unittest.TestCase):
    def setUp(self):
        self.agent = Agent(MagicMock(), {}, MagicMock(), MagicMock(), lambda *_: True, planning=True)
        self.agent.store.memories.return_value = []
        self.calls = []

        def execute(call):
            self.calls.append((call.name, call.arguments))
            return {"handle": 42, "title": "Editor"} if call.name == "target_window" else {"verified": True}

        self.agent.execute = execute

    def test_unaddressed_command_acts_on_the_window_in_front_without_the_model(self):
        self.agent.run("Jarvis, click Save")
        self.assertEqual(self.calls, [("target_window", {}),
                                      ("control_action", {"handle": 42, "name": "Save", "action": "invoke"})])
        self.agent.model.complete.assert_not_called()

    def test_named_window_is_not_replaced_by_the_window_in_front(self):
        self.agent.run("in window 9, scroll down")
        self.assertEqual(self.calls, [("press_key", {"handle": 9, "key": "pagedown"})])


if __name__ == "__main__":
    unittest.main()
