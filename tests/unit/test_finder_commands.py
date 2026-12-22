"""Spoken questions about what Jarvis can do reach the tool finder, and ordinary requests are left alone."""
import unittest

from jarvis.agent.commands import match_command
from jarvis.agent.finder_commands import match_finder


class FinderPhraseTests(unittest.TestCase):
    def test_asking_for_a_tool_by_its_job(self):
        cases = {"what tool could do a tip": "a tip", "find a tool for converting units": "converting units",
                 "which tool can work out a tip": "a tip", "is there a tool for splitting a bill": "splitting a bill",
                 "do you have a tool to shrink a photo": "shrink a photo"}
        for said, job in cases.items():
            with self.subTest(said):
                call = match_finder(said)
                self.assertEqual((call.name, call.arguments), ("find_tool", {"query": job}))

    def test_asking_what_jarvis_can_do(self):
        for said in ("what can you do", "What tools do you have?", "list your tools", "how many tools do you have"):
            with self.subTest(said):
                call = match_finder(said)
                self.assertEqual((call.name, call.arguments), ("tool_help", {}))

    def test_asking_what_it_can_do_about_a_topic(self):
        call = match_finder("what can you do with my files")
        self.assertEqual((call.name, call.arguments), ("tool_help", {"topic": "my files"}))

    def test_ordinary_requests_are_left_alone(self):
        for said in ("help with my essay", "open notepad", "what is the weather", "tools", "help", "what tool",
                     "find a file called report"):
            with self.subTest(said):
                self.assertIsNone(match_finder(said))

    def test_it_is_reached_through_the_normal_command_path(self):
        self.assertEqual(match_command("what tools do you have").name, "tool_help")


if __name__ == "__main__":
    unittest.main()
