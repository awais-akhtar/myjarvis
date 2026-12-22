import tempfile
import threading
import unittest

from jarvis.tools.base import Tool
from jarvis.tools.skillpack import build_skills
from jarvis.tools.tool_finder import MAX_SAY, ToolFinder

# Everyday ways of asking, each with the tool that should answer.
QUERIES = (
    ("work out a tip", "tip_amount"),
    ("how much does my phone plan cost me a month", "subscription_total"),
    ("which program is using a port", "port_users"),
    ("remind me what water i drank", "water_today"),
    ("turn this into capital letters", "change_case"),
    ("when is my next birthday", "birthday_next"),
    ("what's my body mass index", "bmi"),
    ("split names into teams", "pick_teams"),
    ("check a file's checksum", "file_hash"),
    ("convert hex to binary", "base_convert"),
    ("how many days until christmas", "days_until"),
    ("how much is it with 20 percent off", "discount_price"),
    ("is this number prime", "prime_check"),
    ("flip a coin for me", "flip_coin"),
    ("how long will this article take to read", "reading_time"),
    ("what is eating all my memory", "top_programs"),
    ("how much free space is left on my drives", "disk_report"),
    ("how much battery do i have left", "battery_report"),
    ("websites will not load", "flush_dns"),
    ("write this in morse code", "morse_code"),
    ("i spent ten dollars on lunch", "expense_add"),
    ("what is the time in tokyo", "world_time"),
    ("what weekday was i born on", "day_of_week"),
    ("how old am i", "age_from_birthdate"),
    ("when does my warranty run out", "warranty_expiring"),
    ("i slept seven hours last night", "sleep_log"),
    ("how many steps did i walk this week", "steps_week"),
    ("back up my documents folder", "backup_folder"),
    ("find duplicate files", "find_duplicate_files"),
    ("which files are taking up the most space", "find_large_files"),
    ("start a twenty five minute focus timer", "pomodoro_start"),
    ("convert miles to kilometres", "convert_units"),
    ("how much will petrol cost for my trip", "fuel_cost"),
    ("what is my monthly mortgage repayment", "loan_payment"),
    ("turn a title into a web address slug", "slugify"),
    ("remove repeated lines", "dedupe_lines"),
    ("which programs start when windows boots", "startup_apps"),
    ("what graphics card do i have", "gpu_info"),
    ("put this list in random order", "shuffle_list"),
    ("who buys a gift for whom in secret santa", "secret_santa"),
    ("what is my star sign", "zodiac_sign"),
    ("how many cups is 500 grams of flour", "cooking_convert"),
    ("how many calories do i burn resting", "bmr"),
    ("what is the date 90 days from now", "date_offset"),
    ("how many working days between two dates", "business_days_between"),
    ("i took my pills", "medication_log"),
    ("i watered the fern", "plant_water"),
    ("jot down an idea", "note_add"),
    ("read me my shopping list", "shopping_read"),
    ("how many calories have i eaten today", "calorie_today"),
    ("which bills are due soon", "bill_due"),
    ("spell my name with the phonetic alphabet", "nato_spell"),
    ("which usb things are plugged in", "usb_devices"),
    ("what colour is this hex code", "color_convert"),
    ("is my wifi connected", "network_report"),
    ("how much weight have i lost", "weight_trend"),
    ("how is my mood this week", "mood_summary"),
    ("when is easter", "easter_date"),
    ("what is the weather like with the wind chill", "wind_chill"),
    ("how much should i leave as a gratuity", "tip_amount"),
    ("make me a strong password", "make_password"),
    ("what is 15 percent of 240", "percent_of"),
    ("how many words are on my clipboard", "clipboard_word_count"),
    ("list the biggest files in my downloads", "find_large_files"),
    ("empty my temp files", "temp_clean"),
    ("what's my ip address", "network_report"),
    ("how long has my computer been on", "uptime_report"),
    ("add milk to my shopping list", "shopping_add"),
    ("how many days until my holiday", "countdown_days"),
    ("save a note about the meeting", "note_add"),
    ("write in my diary", "journal_add"),
    ("what is the median of these numbers", "median_numbers"),
    ("is 2024 a leap year", "leap_year"),
    ("which week of the year is it", "week_number"),
    ("how fast was my run", "pace_calculator"),
    ("add tax to this price", "add_percent"),
    ("how much will 1000 grow with compound interest", "compound_interest"),
    ("read this text out loud", "read_aloud"),
    ("what printers are installed", "list_printers"),
    ("check that my json is valid", "json_check"),
    ("find email addresses in this text", "extract_emails"),
    ("what is the most common word here", "word_frequency"),
    ("is this word a palindrome", "palindrome_check"),
    ("decode base 64", "base64_text"),
    ("what year is it in the chinese zodiac", "chinese_zodiac"),
    ("pick a restaurant for me", "decide_for_me"),
    ("give me a quick workout", "workout_idea"),
    ("help me calm down", "breathing_exercise"),
    ("who do i owe money to", "lend_find"),
    ("when did i last service my car", "car_find"),
    ("what stopped working in windows recently", "recent_errors"),
    ("which windows updates did i install", "windows_updates"),
    ("how many rows in this csv", "csv_summary"),
    ("take a picture of my screen", "window_screenshot"),
    ("how big is this photo", "image_info"),
    ("shrink an image", "convert_image"),
    ("what phone number does john have", "contact_find"),
    ("show my bookmarks", "bookmark_find"),
    ("convert 70 fahrenheit to celsius", "convert_units"),
)


def fake_tools():
    def make(text, approval=False):
        return Tool(text, lambda: "ok", {}, (), approval)
    return {
        "tip_amount": make("Tip and total for a bill."),
        "water_log": make("Log water in ml."),
        "water_today": make("Summarise logged water."),
        "delete_everything": make("Delete every expense.", True),
        "change_case": make("Change text to upper, lower or title case."),
        "port_users": make("Which program is using a network port."),
        "flip_coin": make("Flip a coin."),
        "weird_approval": make("Restart a service.", lambda args: True),
    }


EXAMPLES = {"tip_amount": "tip 18 percent on 84.50", "water_today": "how much water did I drink today"}


class FakeToolTests(unittest.TestCase):
    def setUp(self):
        self.tools = fake_tools()
        self.finder = ToolFinder(lambda: self.tools, lambda: EXAMPLES)

    def test_finds_best_tool_with_example(self):
        result = self.finder.find_tool("work out a tip")
        self.assertTrue(result["verified"])
        self.assertTrue(result["say"].startswith("tip amount:"), result["say"])
        self.assertIn("Say: 'tip 18 percent on 84.50'", result["say"])

    def test_names_are_spoken_without_underscores(self):
        self.assertNotIn("_", self.finder.find_tool("which program uses a port")["say"])

    def test_marks_tools_that_ask_first(self):
        say = self.finder.find_tool("delete every expense")["say"]
        self.assertIn("delete everything", say)
        self.assertIn("Asks first", say)
        self.assertIn("May ask first", self.finder.find_tool("restart a service")["say"])

    def test_nothing_found_says_so(self):
        result = self.finder.find_tool("quantum entanglement of purple walruses")
        self.assertFalse(result["verified"])
        self.assertIn("could not find", result["say"])

    def test_returns_at_most_three(self):
        tools = {f"water_tool_{n}": Tool("Water.", lambda: 1, {}) for n in range(9)}
        say = ToolFinder(lambda: tools).find_tool("water tool")["say"]
        self.assertEqual(say.count("water tool "), 3, say)

    def test_rebuilds_when_tools_are_added(self):
        self.assertFalse(self.finder.find_tool("make a password")["verified"])
        self.tools["make_password"] = Tool("Put a new strong password on the clipboard.", lambda: 1, {})
        result = self.finder.find_tool("make a password")
        self.assertTrue(result["verified"])
        self.assertTrue(result["say"].startswith("make password"))

    def test_lazy_tools_not_read_until_used(self):
        calls = []
        finder = ToolFinder(lambda: calls.append(1) or {})
        self.assertEqual(calls, [])
        finder.find_tool("anything at all")
        self.assertTrue(calls)

    def test_finder_does_not_list_itself(self):
        tools = dict(self.tools)
        finder = ToolFinder(lambda: tools)
        tools.update(finder.tools())
        self.assertNotIn("find tool", finder.find_tool("find which tool does a job")["say"].split(":")[0])

    def test_tools_schema(self):
        tools = self.finder.tools()
        self.assertEqual(set(tools), {"find_tool", "tool_help"})
        self.assertEqual(tools["find_tool"].required, ("query",))
        self.assertEqual(tools["find_tool"].fields, {"query": "string"})
        self.assertEqual(tools["tool_help"].fields, {"topic": "string"})
        self.assertEqual(tools["tool_help"].required, ())
        tools["find_tool"].validate({"query": "tip"})
        tools["tool_help"].validate({})

    def test_tool_help_overview_uses_given_categories(self):
        finder = ToolFinder(lambda: self.tools, categories={"Water": ["water_log", "water_today", "missing"],
                                                            "Fun": ["flip_coin"], "Empty": ["nothing"]})
        say = finder.tool_help()["say"]
        self.assertIn("I have 3 tools", say)
        self.assertIn("Water 2", say)
        self.assertIn("Fun 1", say)
        self.assertNotIn("Empty", say)

    def test_tool_help_topic_lists_category_then_best_matches(self):
        finder = ToolFinder(lambda: self.tools, categories={"Water": ["water_log", "water_today"]})
        self.assertIn("water log, water today", finder.tool_help("water")["say"])
        self.assertIn("Best matches", finder.tool_help("flip a coin")["say"])
        self.assertFalse(finder.tool_help("zzzz qqqq")["verified"])

    def test_derived_groups_when_no_categories(self):
        say = self.finder.tool_help()["say"]
        self.assertIn("I have 8 tools", say)

    def test_no_tools_yet(self):
        finder = ToolFinder(lambda: {})
        self.assertFalse(finder.find_tool("tip")["verified"])
        self.assertFalse(finder.tool_help()["verified"])

    def test_failing_providers_do_not_raise(self):
        def boom():
            raise RuntimeError("not ready")
        finder = ToolFinder(boom, boom)
        self.assertFalse(finder.find_tool("tip")["verified"])
        self.assertFalse(finder.tool_help("x")["verified"])


class RobustnessTests(unittest.TestCase):
    def setUp(self):
        self.finder = ToolFinder(fake_tools)

    def test_empty_query_raises_helpful_error(self):
        for query in ("", "   ", "\n\t"):
            with self.assertRaises(ValueError) as caught:
                self.finder.find_tool(query)
            self.assertIn("what you want", str(caught.exception))

    def test_odd_input_never_raises(self):
        odd = ["???", "!!!!", "a", "日本語のテキスト", "\ud800", "tip \udfff water", "😀" * 50, "x" * 100000,
               "the and of", "\x00\x01", "tip " * 20000, None, 123, ["a"]]
        for query in odd:
            for call in (self.finder.find_tool, self.finder.tool_help):
                result = call(query) if query not in (None,) else call("None")
                self.assertIsInstance(result["say"], str)
                self.assertIsInstance(result["verified"], bool)
                result["say"].encode("utf-8")

    def test_length_limit(self):
        tools = {f"tool_{i}_with_a_long_name_about_tips": Tool("Tip and total for a bill, " * 12, lambda: 1, {}, True)
                 for i in range(10)}
        finder = ToolFinder(lambda: tools, lambda: {n: "tip " * 60 for n in tools})
        say = finder.find_tool("tip for a bill")["say"]
        self.assertLessEqual(len(say), MAX_SAY)
        self.assertTrue(finder.find_tool("tip " * 5000)["say"])


class RealToolTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.tools = build_skills(tempfile.mkdtemp(), None)
        cls.finder = ToolFinder(lambda: cls.tools)

    def rank(self, query):
        return [name for name, _ in self.finder.search(query, limit=3)]

    def test_retrieval_quality(self):
        top1 = top3 = 0
        misses = []
        for query, expected in QUERIES:
            self.assertIn(expected, self.tools, expected)
            ranked = self.rank(query)
            top1 += ranked[:1] == [expected]
            top3 += expected in ranked
            if expected not in ranked[:1]:
                misses.append(f"{query!r}: wanted {expected}, got {ranked}")
        total = len(QUERIES)
        print(f"\nTool finder on {len(self.tools)} tools: top-1 {top1}/{total} = {top1 / total:.0%}, "
              f"top-3 {top3}/{total} = {top3 / total:.0%}")
        report = "\n".join(misses)
        self.assertGreaterEqual(len(QUERIES), 30)
        self.assertGreaterEqual(top3 / total, 0.85, f"top-3 too low; misses:\n{report}")
        self.assertGreaterEqual(top1 / total, 0.60, f"top-1 too low; misses:\n{report}")

    def test_answers_are_short_and_spoken(self):
        for query, _ in QUERIES:
            result = self.finder.find_tool(query)
            self.assertLessEqual(len(result["say"]), MAX_SAY, query)
            self.assertTrue(result["verified"], query)

    def test_gibberish_finds_nothing(self):
        for query in ("purple elephant quantum trampoline", "zxqv wplk", "asdf qwer"):
            self.assertFalse(self.finder.find_tool(query)["verified"], query)

    def test_overview_lists_all_tools(self):
        say = self.finder.tool_help()["say"]
        self.assertIn(f"I have {len(self.tools)} tools", say)
        self.assertLessEqual(len(say), 500)

    def test_derived_groups_cover_few_other(self):
        groups = self.finder._groups()
        self.assertLessEqual(len(groups), 12)
        self.assertLess(len(groups.get("Other", [])), len(self.tools) * 0.25, groups.get("Other"))
        self.assertEqual(sum(len(m) for m in groups.values()), len(self.tools))

    def test_topic_browse(self):
        say = self.finder.tool_help("health")["say"]
        self.assertIn("bmi", say)


if __name__ == "__main__":
    unittest.main()


class ReportedMissTests(unittest.TestCase):
    """Questions that used to rank a wrong tool first."""

    @classmethod
    def setUpClass(cls):
        from jarvis.agent.daily_commands import EXAMPLES
        cls.tools = build_skills(tempfile.mkdtemp(), None)
        cls.finder = ToolFinder(lambda: cls.tools, lambda: EXAMPLES)

    def first(self, query):
        found = self.finder.search(query, limit=1)
        return found[0][0] if found else None

    def test_who_do_i_owe_finds_the_lent_and_borrowed_list(self):
        self.assertEqual(self.first("who do I owe money to"), "lend_find")
        self.assertEqual(self.first("who owes me money"), "lend_find")

    def test_a_question_about_a_birthday_looks_it_up_instead_of_saving_one(self):
        self.assertIn(self.first("when is john's birthday"), {"birthday_find", "birthday_next"})

    def test_how_long_since_a_restart_is_uptime(self):
        self.assertEqual(self.first("how long have I been up without restart"), "uptime_report")

    def test_leaving_money_for_the_waiter_is_a_tip(self):
        self.assertEqual(self.first("how much do I leave for the waiter"), "tip_amount")

    def test_a_request_to_save_still_finds_the_saving_tool(self):
        self.assertEqual(self.first("add a birthday for john"), "birthday_add")


class IndexRaceTests(unittest.TestCase):
    def test_searching_while_the_tools_change_never_fails(self):
        tools = fake_tools()
        finder = ToolFinder(lambda: dict(tools), lambda: EXAMPLES)
        failures, done = [], threading.Event()

        def changing():
            for number in range(150):
                tools[f"extra_{number}"] = Tool(f"Does extra job {number}.", lambda: "ok", {}, (), False)
                if number % 3 == 0:
                    tools.pop(f"extra_{number - 1}", None)
            done.set()

        def searching():
            while not done.is_set():
                try:
                    finder.search("how much should I tip")
                except Exception as error:  # noqa: BLE001 - any failure is the thing under test
                    failures.append(repr(error))

        threads = [threading.Thread(target=changing)] + [threading.Thread(target=searching) for _ in range(3)]
        for thread in threads:
            thread.start()
        for thread in threads:
            thread.join(30)
        self.assertEqual(failures, [])
