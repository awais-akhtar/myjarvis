"""Window commands as people say them, and which window "this" means."""
import unittest
from unittest.mock import patch

from jarvis.agent.commands import match_command, strip_address
from jarvis.agent.window_commands import match_window
from jarvis.tools import window_voice


class WindowPhraseTests(unittest.TestCase):
    def test_everyday_wording_reaches_the_window_tool(self):
        cases = {"Jarvis, can you minimize this application?": ("minimize", ""),
                 "maximize the window": ("maximize", ""),
                 "minimise the app please": ("minimize", ""), "close this application": ("close", ""),
                 "minimize chrome": ("minimize", "chrome"), "make this full screen": ("maximize", ""),
                 "snap it right": ("right", ""), "move this window to the left": ("left", ""),
                 "switch to chrome": ("focus", "chrome"), "hide yourself": ("minimize", "jarvis")}
        for phrase, (action, name) in cases.items():
            call = match_command(strip_address(phrase))
            self.assertEqual((call.name, call.arguments), ("window_state", {"action": action, "name": name}), phrase)

    def test_tabs_and_popups_are_left_to_their_own_commands(self):
        for phrase in ("close this tab", "close the popup", "close the test browser", "restore layout work"):
            self.assertIsNone(match_window(phrase), phrase)

    def test_this_window_may_be_jarvis_but_never_the_orb(self):
        front = {"handle": 1, "title": "Jarvis  |  Conversation and settings"}
        with patch.object(window_voice.desktop, "active_window", return_value=front):
            self.assertEqual(window_voice.find_window(""), front)
        with patch.object(window_voice.desktop, "active_window", return_value={"handle": 2, "title": "Jarvis Orb"}), \
                patch.object(window_voice.desktop, "target_window", return_value={"handle": 3, "title": "Notes"}):
            self.assertEqual(window_voice.find_window("")["handle"], 3)


if __name__ == "__main__":
    unittest.main()
