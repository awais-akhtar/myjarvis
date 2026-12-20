import inspect
import random
import unittest
from datetime import UTC, datetime
from unittest import mock

from jarvis.agent.brain_commands import match_brain
from jarvis.agent.commands import match_command, strip_address
from jarvis.tools import skills_brain
from jarvis.tools.clipboard_history import looks_secret
from jarvis.tools.skills_brain import BrainSkills


class Board:
    def __init__(self, text=""):
        self.text = text

    def get(self):
        return self.text

    def set(self, text):
        self.text = text


def make(text="", now=datetime(2026, 12, 19, 12, 0, tzinfo=UTC)):
    board = Board(text)
    return BrainSkills(lambda: now, board.get, board.set, rng=random.Random(1)), board


def run(phrase, skills=None):
    call = match_brain(phrase)
    assert call is not None, phrase
    tool = (skills or make()[0]).tools()[call.name]
    tool.validate(call.arguments)
    return tool.function(**call.arguments)


class BrainSkillTests(unittest.TestCase):
    def test_maths(self):
        for phrase, expected in [
            ("what is 15 percent of 240", "36"), ("square root of 81", "9"), ("12 times 9", "108"),
            ("what's twelve times nine", "108"), ("what is 200 plus 10 percent", "220"),
            ("calculate 2 to the power of 10", "1024"), ("what is one hundred and five minus 5", "100"),
            ("what is 1,000 divided by 8", "125"), ("what is 0.1 plus 0.2", "0.3"),
        ]:
            with self.subTest(phrase=phrase, expected=expected):
                assert run(phrase) == {"say": f"The answer is {expected}.", "verified": True}

    def test_maths_failures(self):
        for phrase in ["what is 1 divided by 0", "what is 9 to the power of 9999999",
                                            "what is 0 minus 8 to the power of 0.5 plus 0 divided by 0"]:
            with self.subTest(phrase=phrase):
                call = match_brain(phrase)
                if call:
                    assert make()[0].calculate(**call.arguments)["verified"] is False

    def test_no_real_answer(self):
        self.assertEqual(make()[0].calculate("square root of -4")["verified"], False)

    def test_calculator_never_runs_code(self):
        skills = make()[0]
        for text in ("__import__('os')", "sqrt.__class__", "(1).__class__", "open('x')"):
            assert skills.calculate(text)["verified"] is False

    def test_units(self):
        for phrase, part in [
            ("convert 5 km to miles", "3.1069 miles"), ("what is 100 fahrenheit in celsius", "37.78 degrees Celsius"),
            ("how many feet in 2 miles", "10560 feet"), ("10 kg in pounds", "22.0462 pounds"),
            ("how many ounces in a cup", "8 US fluid ounces"), ("convert 2 gb to mb", "2048 megabytes"),
            ("100 km/h to mph", "62.1371 miles per hour"), ("convert 0 celsius to kelvin", "273.15 kelvin"),
        ]:
            with self.subTest(phrase=phrase, part=part):
                assert part in run(phrase)["say"]

    def test_dates(self):
        for phrase, part in [
            ("how many days until 14 August", "238 days"), ("how many days until christmas", "6 days"),
            ("how many days since 1 December", "18 days"), ("what day is 5 March 2027", "Friday, 5 March 2027"),
            ("date 90 days from today", "19 March 2027"),
            ("what is the date in 3 weeks", "9 January 2027"),
            ("what was the date 10 days ago", "9 December 2026"),
            ("date 1 month after 31 January 2027", "28 February 2027"),
            ("how many days between 1 March and 5 April", "35 days"),
        ]:
            with self.subTest(phrase=phrase, part=part):
                assert part in run(phrase)["say"]

    def test_world_clock_with_and_without_database(self):
        assert "17:00" in run("what time is it in Karachi")["say"]

        def missing(name):
            raise skills_brain.ZoneInfoNotFoundError(name)

        patcher = mock.patch.object(skills_brain, "ZoneInfo", missing)
        patcher.start()
        self.addCleanup(patcher.stop)
        for when, city, shown in [
            (datetime(2026, 7, 1, 12, tzinfo=UTC), "london", "13:00"),
            (datetime(2026, 12, 1, 12, tzinfo=UTC), "new york", "07:00"),
            (datetime(2026, 3, 8, 6, 59, tzinfo=UTC), "new york", "01:59"),
            (datetime(2026, 3, 8, 7, 0, tzinfo=UTC), "new york", "03:00"),
            (datetime(2026, 12, 1, 12, tzinfo=UTC), "sydney", "23:00"),
            (datetime(2026, 7, 1, 12, tzinfo=UTC), "cairo", "15:00"),
        ]:
            say = make(now=when)[0].world_time(city)["say"]
            assert shown in say and "built-in offsets" in say

    def test_bill(self):
        for phrase, part in [
            ("what is a 15% tip on 80", "total is 92"), ("split 100 between 3 people", "33.34 (rounded up)"),
            ("split a bill of 120 with 10 percent tip four ways", "pays 33."),
        ]:
            with self.subTest(phrase=phrase, part=part):
                assert part in run(phrase)["say"]

    def test_chance(self):
        for phrase in ["flip a coin", "roll a dice", "roll two dice", "roll a d20",
                                            "pick between tea and coffee", "choose between red, green or blue",
                                            "give me a random number", "random number between 5 and 1"]:
            with self.subTest(phrase=phrase):
                assert run(phrase)["verified"]

    def test_password_is_copied_and_never_said(self):
        for phrase, length in [("generate a password", 20), ("make me a strong 32 character password", 32),
                                                    ("create a password of 8 characters", 16)]:
            with self.subTest(phrase=phrase, length=length):
                skills, board = make()
                result = run(phrase, skills)
                assert result["verified"] and len(board.text) == length and board.text not in result["say"]
                assert looks_secret(board.text)  # so Jarvis's clipboard history never keeps it

    def test_password_error_does_not_leak(self):
        def broken(text):
            raise RuntimeError(text)

        assert BrainSkills(clipboard_get=str, clipboard_set=broken).make_password() == {
            "say": "I could not put a password on the clipboard.", "verified": False}

    def test_clipboard_changes(self):
        for phrase, before, after in [
            ("make my clipboard uppercase", "Hi there", "HI THERE"), ("lowercase the clipboard", "Hi", "hi"),
            ("make the clipboard title case", "don't STOP", "Don't Stop"),
            ("sort the lines in my clipboard", "b\nA\nc", "A\r\nb\r\nc"),
            ("remove duplicate lines from my clipboard", "a\r\nb\r\na", "a\r\nb"),
        ]:
            with self.subTest(phrase=phrase, before=before, after=after):
                skills, board = make(before)
                assert run(phrase, skills)["verified"] and board.text == after

    def test_word_count_and_empty_clipboard(self):
        assert "3 words" in run("count the words in my clipboard", make("one two\nthree")[0])["say"]
        skills, board = make("")
        assert skills.clipboard_transform("upper")["verified"] is False and board.text == ""

    def test_tools_contract(self):
        tools = make()[0].tools()
        assert set(tools) >= BrainSkills.ACTIONS
        for name, tool in tools.items():
            parameters = inspect.signature(tool.function).parameters
            assert set(parameters) == set(tool.fields), name
            assert {k for k, p in parameters.items() if p.default is p.empty} == set(tool.required), name
            assert bool(tool.approval) == (name in BrainSkills.ACTIONS), name
        assert BrainSkills().tools()

    def test_does_not_steal(self):
        for phrase in [
            "open notepad", "volume 50", "set volume to 30", "what is on my clipboard", "clear the clipboard",
            "convert report.docx to pdf", "what is the weather in London", "what time is it", "what day is it today",
            "what is my ip", "2026-12-19", "roll back", "pick up where we left off", "define entropy",
            "copy hello to clipboard", "snap left", "what is python", "how many words in notes.txt",
            "move it to the left", "set brightness to 50", "call 555-1234",
        ]:
            with self.subTest(phrase=phrase):
                assert match_brain(phrase) is None

    def test_free_of_existing_commands(self):
        for phrase in [
            "what is 15 percent of 240", "square root of 81", "12 times 9", "convert 5 km to miles",
            "how many days until 14 August", "what day is 5 March 2027", "date 90 days from today",
            "what time is it in Tokyo", "split 100 between 3 people", "flip a coin", "roll a dice",
            "pick between tea and coffee", "generate a password", "count the words in my clipboard",
            "make my clipboard uppercase",
        ]:
            with self.subTest(phrase=phrase):
                assert match_command(strip_address(phrase)) == match_brain(strip_address(phrase))
                assert match_brain(strip_address("Jarvis, " + phrase))
