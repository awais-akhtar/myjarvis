"""Tests for explicit window routing and cooperative pause."""
import threading
import unittest

from jarvis.agent.commands import match_window_command, window_title_request
from jarvis.agent.intents import split_actions
from jarvis.agent.stop import Stop


class WindowControlTests(unittest.TestCase):
    def test_named_controls_use_current_window(self):
        call = match_window_command("set Search to 'quarterly report'", 42)
        self.assertEqual(call.arguments, {"handle": 42, "name": "Search",
                                          "action": "set_text", "text": "quarterly report"})
        self.assertIsNone(match_window_command("click Find", None))
        self.assertEqual(match_window_command("click Find", 42).arguments["action"], "invoke")

    def test_window_titles_and_quoted_typing(self):
        self.assertEqual(window_title_request('switch to "Notepad"'), ("focus", "Notepad"))
        self.assertEqual(window_title_request("close window Calculator"), ("close", "Calculator"))
        self.assertEqual(match_window_command("type 'hello'", 12).arguments["text"], "hello")

    def test_natural_action_sequence_keeps_quoted_text(self):
        self.assertEqual(split_actions("open Notepad and type 'click Find and close window' "
                                       "and click 'Save'"),
                         ["open Notepad", "type 'click Find and close window'", "click 'Save'"])
        self.assertEqual(match_window_command("close window 12", None).arguments["action"], "close")
        self.assertEqual(match_window_command("toggle 'Enabled'", 12).arguments["name"], "Enabled")

    def test_stop_releases_paused_work(self):
        stop = Stop()
        self.assertTrue(stop.toggle_pause())
        finished = threading.Event()
        def worker():
            try:
                stop.check()
            except InterruptedError:
                finished.set()
        thread = threading.Thread(target=worker)
        thread.start()
        self.assertFalse(finished.wait(0.05))
        stop.stop()
        self.assertTrue(finished.wait(1))
        thread.join()
