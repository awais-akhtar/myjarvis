"""Spoken phrases for the everyday skill packs reach the right tool with arguments that tool accepts."""
import random
import string
import tempfile
import unittest
from datetime import datetime

from jarvis.agent import skill_commands
from jarvis.agent.daily_commands import CATALOG, EXAMPLES, match_daily, spoken_number
from jarvis.agent.skill_commands import MATCHERS, match_skills
from jarvis.tools.skills_calc import CalcSkills
from jarvis.tools.skills_decide import DecideSkills
from jarvis.tools.skills_machine import MachineSkills
from jarvis.tools.skills_text import TextSkills
from jarvis.tools.skills_tracker import TrackerSkills

NOW = datetime(2026, 5, 20, 10, 0)


def all_tools(folder):
    tools = {}
    for pack in (CalcSkills(), TextSkills(clipboard=lambda: "Hello World, hello again", copy=lambda text: None),
                 TrackerSkills(folder, now=lambda: NOW), DecideSkills(), MachineSkills(shell=lambda *a, **k: "")):
        tools.update(pack.tools())
    return tools


def old_skills(text):
    """What the skill matchers answered before the daily phrases were added."""
    for matcher in MATCHERS:
        if matcher is not match_daily and (call := matcher(text)):
            return call
    return None


def args(text):
    call = match_daily(text)
    return (call.name, call.arguments) if call else None


class EveryToolIsReachableTests(unittest.TestCase):
    def setUp(self):
        self._folder = tempfile.TemporaryDirectory()
        self.addCleanup(self._folder.cleanup)
        self.tools = all_tools(self._folder.name)

    def test_every_new_tool_has_an_example(self):
        self.assertEqual(set(self.tools), set(EXAMPLES))
        self.assertGreaterEqual(len(self.tools), 130)

    def test_every_example_reaches_its_tool_through_the_skill_matchers(self):
        for entry in CATALOG:
            with self.subTest(tool=entry.tool, example=entry.example):
                call = match_skills(entry.example)
                self.assertIsNotNone(call)
                self.assertEqual(call.name, entry.tool)
                self.assertEqual(call.id, "direct")
                self.tools[call.name].validate(call.arguments)
                self.assertTrue(set(call.arguments) <= set(self.tools[call.name].fields))

    def test_examples_also_work_with_an_address_and_politeness(self):
        for tool, example in EXAMPLES.items():
            with self.subTest(tool=tool):
                self.assertEqual(match_daily(f"Jarvis, please {example}."), match_daily(example))
                self.assertEqual(match_daily(example.upper()).name, tool)

    def test_example_arguments_run_without_crashing(self):
        for entry in CATALOG:
            if entry.tool in MachineSkills(shell=lambda *a, **k: "").tools():
                continue
            with self.subTest(tool=entry.tool, example=entry.example):
                call = match_daily(entry.example)
                try:
                    result = self.tools[entry.tool].function(**call.arguments)
                except ValueError:
                    continue  # a polite refusal such as "I need the items" is fine
                self.assertIn("say", result)


class ArgumentTests(unittest.TestCase):
    def test_values_from_sentences(self):
        for text, expected in {
            "find 15 percent of 80": ("percent_of", {"percent": "15", "number": "80"}),
            "how much should i tip on 84.50": ("tip_amount", {"bill": "84.50"}),
            "what tip should i leave on 84.50 at 18 percent": ("tip_amount", {"bill": "84.50", "percent": "18"}),
            "log 500 ml of water": ("water_log", {"value": "500"}),
            "i drank a glass of water": ("water_log", {"value": "250"}),
            "i drank 2 glasses of water": ("water_log", {"value": "500"}),
            "log 1.5 litres of water": ("water_log", {"value": "1500"}),
            "how much water today": ("water_today", {"days": "1"}),
            "how much water did i drink this week": ("water_today", {"days": "7"}),
            "how much water have i had in the last 3 days": ("water_today", {"days": "3"}),
            "note that the dentist is on monday": ("note_add", {"text": "the dentist is on monday"}),
            "what's my bmi at 70 kilos and 175 centimetres": ("bmi", {"weight_kg": "70", "height_cm": "175"}),
            "bmi for 70 kg and 1.75 metres": ("bmi", {"weight_kg": "70", "height_cm": "175"}),
            "what is 255 in hex": ("base_convert", {"number": "255", "to_base": "16", "from_base": "10"}),
            "convert ff from hex to decimal": ("base_convert", {"number": "ff", "from_base": "16", "to_base": "10"}),
            "pick for me pizza or sushi": ("decide_for_me", {"options": "pizza or sushi"}),
            "make this uppercase": ("change_case", {"case": "upper"}),
            "make title case": ("change_case", {"case": "title"}),
            "sort these lines from z to a": ("sort_lines", {"order": "z-a"}),
            "i weigh 160 pounds": ("weight_log", {"value": "72.6"}),
            "i slept seven and a half hours": ("sleep_log", {"value": "7.5"}),
            "i ran for 1 hour": ("exercise_log", {"value": "60", "note": "ran"}),
            "add a contact called John Smith with phone 555 1234": ("contact_add",
                                                                    {"name": "John Smith", "phone": "555 1234"}),
            "john's birthday is 3rd of may": ("birthday_add", {"name": "john", "date": "3rd may"}),
            "i lent my drill to john": ("lend_add", {"what": "my drill", "who": "john", "direction": "lent to"}),
            "i borrowed a ladder from dave": ("lend_add", {"what": "a ladder", "who": "dave",
                                                           "direction": "borrowed from"}),
            "compound interest on 10000 at 5 percent for 3 years compounded monthly":
                ("compound_interest", {"principal": "10000", "rate": "5", "years": "3", "per_year": "12"}),
            "what is the wind chill at minus 5 degrees with 20 km/h wind":
                ("wind_chill", {"temperature_c": "-5", "wind_kmh": "20"}),
            "how many grams are in 2 cups": ("cooking_convert", {"to_unit": "grams", "amount": "2",
                                                                "from_unit": "cups"}),
            "i took ibuprofen 200 mg": ("medication_log", {"name": "ibuprofen", "dose": "200 mg"}),
            "show the folder tree of downloads": ("folder_tree", {"folder": "~/Downloads"}),
            "what should i cook tonight": ("meal_idea", {"meal": "dinner"}),
            "let's do 4-7-8 breathing": ("breathing_exercise", {"kind": "478"}),
            "md5 of this text": ("hash_text", {"algorithm": "md5"}),
            "twenty five percent off eighty": ("discount_price", {"percent": "25", "price": "80"}),
        }.items():
            with self.subTest(text=text):
                self.assertEqual(args(text), expected)

    def test_spoken_numbers(self):
        for said, digits in {"twenty five": "25", "a hundred": "100", "seven": "7", "three hundred": "300",
                             "half": "0.5", "seven and a half": "7.5", "hello": "hello"}.items():
            self.assertEqual(spoken_number(said), digits)

    def test_a_tool_that_needs_a_year_gets_this_year(self):
        self.assertEqual(args("when is easter")[1]["year"], str(datetime.now().year))

    def test_one_phrase_is_one_tool(self):
        self.assertEqual(args("my mood is 7 out of 10"), ("mood_log", {"value": "7"}))
        self.assertEqual(args("how has my mood been"), ("mood_summary", {}))


# Phrases the older rules own, or that are just ordinary speech: none of them may become an everyday tool.
ORDINARY = (
    "what time is it", "open notepad", "set a timer for 5 minutes", "remember that as notes demo",
    "write a heading saying budget", "read this aloud", "translate this to french", "calculate 6 times 7",
    "convert 5 km to miles", "close the last two tabs", "scroll down", "save it", "undo that",
    "what is using port 8080", "show me recent errors", "flush the dns cache", "weather in London",
    "define serendipity", "my name is Awais", "what is 15 percent of 240", "what is a 15% tip on 80",
    "tip 18 percent on 84.50", "count the words in my clipboard", "make my clipboard uppercase",
    "split 100 between 3 people", "flip a coin", "roll a dice", "generate a password", "pick between tea and coffee",
    "how many days until 14 August", "what time is it in Tokyo", "find large files", "battery report",
    "what is my ip address", "what is the cpu usage", "how much ram do i have", "what graphics card do i have",
    "list my printers", "open downloads", "open chrome", "close this window", "click the first one",
    "type hello world", "press enter", "go back", "new tab", "search for cats", "what is python", "tell me a joke",
    "who is the president", "play some music", "pause", "volume up", "take a screenshot", "copy this", "paste",
    "select all", "what's on my screen", "read the page", "summarize this page", "remind me to call mom at 5 pm",
    "add milk to my shopping list", "start the stopwatch", "add habit reading", "shut down the computer",
    "lock the screen", "maximize this window", "snap left", "what day is it today", "how are you", "thank you",
    "good morning", "what can you do", "stop", "cancel", "yes", "no", "okay", "the build returned an error",
    "i took a screenshot", "i took a break", "i walked to the shop", "i drank coffee", "i slept badly",
    "pick the second one", "choose a file", "sort by name", "shuffle my playlist", "delete the file", "delete this",
    "remove this tab", "what is the weather", "is it going to rain", "my birthday is on 5 may",
    "what's my phone number", "note the time", "add a note", "mood", "steps", "water", "when is lunch",
    "where is the downloads folder", "where are my files", "how big is this file", "what is the date",
    "add 5 minutes to the timer", "keep this window on top", "make this bold", "make it bigger", "reverse that",
    "undo", "redo", "write down the number", "how much is 5 plus 5", "what is 12 divided by 4", "square root of 81",
    "call mom", "send an email to john", "open the calculator", "hash of file C:\\x\\a.txt",
    "checksum of the file report.pdf", "what is different between a and b", "compare folders a and b",
    "find empty folders in downloads", "find duplicate files in my pictures", "zip the newest 5 files in downloads",
    "make a checklist", "subscribe to the channel", "bill gates", "the bill is due", "tree", "preview", "usb",
    "cpu", "memory", "gpu", "printers", "updates", "what is the cpu", "decide", "stretch",
)
# Handled by the older rules, which still answer first.
OWNED_BY_OLDER_RULES = (
    "what is 15 percent of 240", "what is a 15% tip on 80", "tip 18 percent on 84.50", "count the words in my "
    "clipboard",
    "make my clipboard uppercase", "sort my clipboard", "convert 2 cups to millilitres", "pick between tea and coffee",
    "write a heading saying budget", "set a timer for 5 minutes", "calculate 6 times 7", "convert 5 km to miles",
    "flush the dns cache", "what is using port 8080", "show me recent errors", "scroll down", "undo that",
    "close the last two tabs", "read this aloud", "md5 hash of this text", "sha256 hash of file report.pdf",
    "generate a password", "split 100 between 3 people", "start the stopwatch", "add habit reading",
    "add milk to my shopping list", "battery report", "find large files",
)


class OrdinarySpeechIsLeftAloneTests(unittest.TestCase):
    def test_corpus_size(self):
        self.assertGreaterEqual(len(set(ORDINARY)), 60)

    def test_ordinary_phrases_are_not_taken(self):
        for text in ORDINARY:
            if text in {"sort my clipboard"}:
                continue
            with self.subTest(text=text):
                self.assertIsNone(match_daily(text))

    def test_older_rules_answer_exactly_as_before(self):
        for text in OWNED_BY_OLDER_RULES:
            with self.subTest(text=text):
                self.assertEqual(match_skills(text), old_skills(text))

    def test_daily_rules_run_last(self):
        self.assertIs(MATCHERS[-1], match_daily)
        self.assertIs(skill_commands.MATCHERS, MATCHERS)

    def test_the_older_skill_phrases_keep_their_answers(self):
        for text in OWNED_BY_OLDER_RULES + ORDINARY:
            with self.subTest(text=text):
                before = old_skills(text)
                if before is not None:
                    self.assertEqual(match_skills(text), before)


class RobustnessTests(unittest.TestCase):
    def test_junk_never_raises(self):
        rng = random.Random(20260521)
        pieces = [call_text for call_text in EXAMPLES.values()]
        pieces += ["percent", "of", "to", "and", "or", ",", "minus", "twenty", "half", "-", ".", "%", "$", "C:\\", "~/",
                   "\u00e9", "\u4e2d\u6587", "\U0001f600", "\n", "\t", "  ", "(", ")", "[", "]", "{", "}", "\\", "?*+"]
        for _ in range(2000):
            kind = rng.random()
            if kind < 0.4:
                text = "".join(rng.choice(string.printable + "\u00e9\u4e2d\u2019") for _ in range(rng.randint(0, 80)))
            elif kind < 0.8:
                text = " ".join(rng.choice(pieces) for _ in range(rng.randint(1, 4)))
            else:
                base = list(rng.choice(pieces))
                for _ in range(rng.randint(1, 4)):
                    if base:
                        base[rng.randrange(len(base))] = rng.choice(string.printable)
                text = "".join(base)
            for function in (match_daily, match_skills):
                result = function(text)
                self.assertTrue(result is None or result.name)

    def test_odd_input_types_and_sizes(self):
        for text in ("", " ", "\n", "x" * 5000, "9" * 400, "0," * 300, None, 5, b"abc"):
            self.assertIsNone(match_daily(text))

    def test_numbers_and_dates_in_the_wrong_place_do_not_crash_the_matcher(self):
        for text in ("find 99999999999999999999 percent of 0", "is  a prime number", "what is  in hex",
                     "convert  from hex to", "how many hours between  and ", "split , into 0 teams"):
            call = match_daily(text)
            self.assertTrue(call is None or isinstance(call.arguments, dict))


if __name__ == "__main__":
    unittest.main()
