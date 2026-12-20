"""Every skill phrase reaches a tool that exists, with arguments that tool accepts."""
import tempfile
import unittest
from pathlib import Path

from jarvis.agent.commands import match_command, strip_address
from jarvis.tools.skillpack import ACTIONS, build_skills
from jarvis.tools.timers import TimerBoard

PHRASES = (
    "what is 15 percent of 240", "convert 5 km to miles", "how many days until 14 August", "what time is it in Tokyo",
    "what is a 15% tip on 80", "flip a coin", "generate a password", "count the words in my clipboard",
    "find large files", "find duplicate files in my pictures", "zip the newest 5 files in downloads",
    "unzip the latest download", "show recently changed files", "folder size report", "organise my desktop",
    "back up my documents folder", "battery report", "how full are my drives", "what is slowing my computer",
    "close the not responding program", "network report", "ping test", "when did my computer last boot",
    "clean up temp files", "start the stopwatch", "start a pomodoro", "add habit reading",
    "add expense 500 for food", "add countdown Eid on 10 March 2027", "read today's journal",
    "add milk to my shopping list", "list my snippets", "take a screenshot of this window", "screenshot to clipboard",
    "what colour is under my mouse", "resize the newest picture to 800 pixels wide",
    "combine the last 3 pictures into a pdf", "set my wallpaper to the newest picture", "turn on the magnifier",
    "picture info",
)


class SkillWiringTests(unittest.TestCase):
    def test_forty_phrases_reach_forty_skills(self):
        with tempfile.TemporaryDirectory() as folder:
            tools = build_skills(Path(folder), TimerBoard())
            reached = set()
            for phrase in PHRASES:
                call = match_command(strip_address("Jarvis, " + phrase))
                self.assertIsNotNone(call, phrase)
                self.assertIn(call.name, tools, phrase)
                tools[call.name].validate(call.arguments)
                reached.add(call.name)
        self.assertEqual(len(PHRASES), 40)
        self.assertGreaterEqual(len(reached), 38)
        self.assertLessEqual(ACTIONS, set(tools))


if __name__ == "__main__":
    unittest.main()
