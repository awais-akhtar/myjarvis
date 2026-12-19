"""Instant answers, new shortcuts, sites, settings pages and computer-info topics."""
import unittest
from datetime import datetime

from jarvis.agent.commands import SITES, key_phrase, match_command
from jarvis.tools.keys import KEY_SEQUENCES
from jarvis.util.quick import CITIES, quick_answer

NOW = datetime(2026, 12, 17, 9, 0).astimezone()


class QuickAnswerTests(unittest.TestCase):
    def test_exact_answers(self):
        cases = {
            "square root of 144": "12", "12 squared": "144", "3 cubed": "27", "factorial of 5": "120",
            "is 17 prime": "Yes, 17 is prime.", "is 18 prime": "No, 18 is not prime.",
            "is 2028 a leap year": "Yes, 2028 is a leap year.",
            "is it a leap year": "No, this year is not a leap year.",
            "percent change from 50 to 75": "That is an increase of 50.00 percent.",
            "percent change from 80 to 60": "That is a decrease of 25.00 percent.",
            "tip on 80 at 15 percent": "The tip is 12.00, for a total of 92.00.",
            "split 120 among 4": "Each person pays 30.00.", "average of 4, 8, 15": "9", "sum of 1 2 3": "6",
            "max of 3, 9, 4": "9", "min of 3, 9, 4": "3", "sort numbers 5 3 9": "3, 5, 9",
            "10 in binary": "1010", "binary of 5": "101", "255 in hex": "FF", "1010 to decimal": "10",
            "1994 in roman numerals": "MCMXCIV", "roman numerals for 4": "IV", "reverse hello": "olleh",
            "spell cat": "C A T", "uppercase hello there": "HELLO THERE", "lowercase HELLO": "hello",
            "count words in 'a b c'": "3", "is 'level' a palindrome": "Yes, level is a palindrome.",
            "is 'hello' a palindrome": "No, hello is not a palindrome.", "what week is it": "It is week 51 of 2026.",
            "what's the date in 30 days": "Saturday, 16 January 2027.",
            "what was the date 2 weeks ago": "Thursday, 03 December 2026.",
            "what day is 25 december 2026": "25 December 2026 is a Friday.",
            "how many days in february": "February has 28 days.",
            "what time is it in tokyo": "It is 18:00 on Thursday in Tokyo.",
            "time in karachi": "It is 14:00 on Thursday in Karachi.",
        }
        for text, answer in cases.items():
            with self.subTest(text):
                self.assertEqual(quick_answer(text, NOW), answer)

    def test_chance_answers_come_from_their_pools(self):
        for text in ("tell me a joke", "fun fact", "give me a quote", "magic 8 ball", "rock paper scissors",
                     "pick one of tea, coffee or juice", "shuffle a, b, c", "a random number", "a random letter"):
            with self.subTest(text):
                self.assertTrue(quick_answer(text, NOW))
        self.assertRegex(quick_answer("a random color", NOW), r"^#[0-9A-F]{6}$")

    def test_unknown_or_unsafe_input_gets_no_answer(self):
        for text in ("what is the weather", "tell me about dogs", "time in london", "factorial of 500",
                     "square root of -4", "pick one of tea", "is it going to rain", "percent change from 0 to 5"):
            with self.subTest(text):
                self.assertIsNone(quick_answer(text, NOW))

    def test_only_cities_without_daylight_saving_are_known(self):
        self.assertNotIn("london", CITIES)
        self.assertNotIn("new york", CITIES)


class TablesTests(unittest.TestCase):
    def test_new_spoken_keys_name_real_shortcuts(self):
        for phrase in ("bold", "reopen closed tab", "next tab", "task manager", "full screen", "emoji picker",
                       "clipboard history", "snipping tool", "hard refresh", "go to top", "save as"):
            with self.subTest(phrase):
                self.assertIn(key_phrase(phrase), KEY_SEQUENCES)
        self.assertEqual(key_phrase("please open a new tab"), "ctrl+t")

    def test_more_websites_and_settings_pages(self):
        self.assertEqual(match_command("open reddit").arguments["url"], "https://reddit.com")
        self.assertEqual(match_command("open google maps").arguments["url"], "https://maps.google.com")
        self.assertGreaterEqual(len(SITES), 25)
        for page, name in (("windows update", "windows update"), ("night light", "night light"), ("vpn", "vpn")):
            with self.subTest(page):
                self.assertEqual(match_command(f"open {page} settings").arguments, {"page": name})

    def test_new_computer_questions_use_fixed_topics(self):
        cases = {"how much ram do i have": "memory", "what's my cpu usage": "cpu",
                 "what processor do i have": "processor",
                 "what windows version is this": "os", "what's my screen resolution": "resolution",
                 "what graphics card do i have": "gpu", "am i online": "internet", "what time zone am i in": "timezone"}
        for text, topic in cases.items():
            with self.subTest(text):
                self.assertEqual(match_command(text).arguments, {"topic": topic})


if __name__ == "__main__":
    unittest.main()
