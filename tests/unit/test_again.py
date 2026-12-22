"""Said alone, "again" repeats the last order whatever it was; it only scrolls when the words say scroll."""
import unittest

from jarvis.agent.chains import AGAIN
from jarvis.agent.commands import match_command


class AgainTests(unittest.TestCase):
    def test_a_bare_again_is_left_for_the_repeat_not_taken_as_a_scroll(self):
        for text in ("again", "once more", "again please"):
            with self.subTest(text):
                self.assertIsNone(match_command(text))
                self.assertTrue(AGAIN.fullmatch(text))

    def test_scroll_wordings_still_scroll(self):
        for text, direction in (("scroll again", ""), ("scroll down again", "down"), ("down again", "down"),
                                ("keep scrolling", "")):
            with self.subTest(text):
                call = match_command(text)
                self.assertEqual((call.name, call.arguments["direction"], call.arguments["amount"]),
                                 ("steer_scroll", direction, "same"))

    def test_a_little_more_is_still_a_small_scroll(self):
        self.assertEqual(match_command("a bit more").arguments["amount"], "small")


if __name__ == "__main__":
    unittest.main()
