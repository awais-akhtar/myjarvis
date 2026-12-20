"""Life skills with a fake clock, timers and clipboard, in a temporary directory."""
import inspect
import tempfile
import unittest
from datetime import datetime, timedelta
from pathlib import Path
from unittest.mock import MagicMock

from jarvis.agent.commands import match_command, match_front_command
from jarvis.agent.life_commands import match_life
from jarvis.agent.personal import handle_personal
from jarvis.agent.routines import routine_steps
from jarvis.agent.timer_commands import match_timer
from jarvis.tools.skills_life import LifeSkills
from jarvis.tools.timers import TimerBoard

PHRASES = {
    "start the stopwatch": ("stopwatch_start", {}),
    "lap": ("stopwatch_lap", {}),
    "stop the stopwatch": ("stopwatch_stop", {}),
    "reset stopwatch": ("stopwatch_reset", {}),
    "show my laps": ("stopwatch_status", {}),
    "start a pomodoro": ("pomodoro_start", {}),
    "start 2 pomodoros": ("pomodoro_start", {"cycles": 2}),
    "stop pomodoro": ("pomodoro_stop", {}),
    "add habit reading": ("habit_add", {"name": "reading"}),
    "habit reading done": ("habit_done", {"name": "reading"}),
    "show my habits": ("habit_list", {}),
    "delete habit reading": ("habit_delete", {"name": "reading"}),
    "add expense 500 for food": ("expense_add", {"amount": "500", "category": "food"}),
    "i spent 12.50 on coffee": ("expense_add", {"amount": "12.50", "category": "coffee"}),
    "how much did i spend today?": ("expense_total", {"period": "today"}),
    "how much have i spent on food this month": ("expense_total", {"period": "month", "category": "food"}),
    "how much did i spend this week": ("expense_total", {"period": "week"}),
    "delete last expense": ("expense_delete_last", {}),
    "clear my expenses": ("expense_clear", {}),
    "add countdown Eid on 10 March 2027": ("countdown_save", {"name": "Eid", "date": "10 March 2027"}),
    "days until Eid?": ("countdown_days", {"name": "Eid"}),
    "list countdowns": ("countdown_list", {}),
    "delete countdown Eid": ("countdown_delete", {"name": "Eid"}),
    "add to my journal: a good day.": ("journal_add", {"text": "a good day."}),
    "read today's journal": ("journal_today", {}),
    "look in my journal for good": ("journal_search", {"query": "good"}),
    "add milk to my shopping list": ("shopping_add", {"item": "milk"}),
    "remove milk from the shopping list": ("shopping_remove", {"item": "milk"}),
    "read my shopping list": ("shopping_read", {}),
    "clear shopping list": ("shopping_clear", {}),
    "save snippet address as 12 Main St.": ("snippet_save", {"name": "address", "text": "12 Main St."}),
    "copy my address": ("snippet_copy", {"name": "address"}),
    "list my snippets": ("snippet_list", {}),
    "delete snippet address": ("snippet_delete", {"name": "address"}),
}


class PhraseTests(unittest.TestCase):
    def test_phrases(self):
        for phrase, expected in PHRASES.items():
            with self.subTest(phrase=phrase):
                call = match_life(phrase)
                self.assertEqual((call.name, call.arguments), expected)

    def test_no_collisions_with_existing_commands(self):
        store = MagicMock()
        for phrase in PHRASES:
            with self.subTest(phrase=phrase):
                self.assertEqual(match_command(phrase), match_life(phrase.rstrip(".")))
                self.assertIsNone(match_front_command(phrase, 1))
                self.assertIsNone(match_timer(phrase))
                self.assertIsNone(handle_personal(phrase, store))
                self.assertIsNone(routine_steps(phrase))

    def test_other_requests_are_left_alone(self):
        for phrase in ("days until christmas", "days until 25 december", "days until friday", "stop", "copy",
                       "copy my clipboard", "copy the path", "create a shopping list", "start a journal",
                       "set a timer for 5 minutes", "cancel the timer", "add milk", "what did i spend money on"):
            with self.subTest(phrase=phrase):
                self.assertIsNone(match_life(phrase))


class SkillTests(unittest.TestCase):
    def setUp(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.now = datetime(2026, 12, 19, 10, 0)
        self.timers = TimerBoard(notify=MagicMock(), clock=lambda: self.now, factory=MagicMock())
        self.clipboard = MagicMock(return_value={"verified": True})
        self.folder = Path(folder.name)
        self.life = LifeSkills(self.folder, self.timers, self.clipboard, clock=lambda: self.now)

    def test_stopwatch(self):
        self.life.stopwatch_start()
        self.now += timedelta(seconds=65)
        self.assertIn("Lap 1: 1 min 5.0 seconds", self.life.stopwatch_lap()["say"])
        self.now += timedelta(seconds=5)
        self.assertIn("Lap 2: 5.0 seconds", self.life.stopwatch_lap()["say"])
        self.assertIn("1 min 10.0", self.life.stopwatch_stop()["say"])
        self.assertFalse(self.life.stopwatch_lap()["verified"])
        self.life.stopwatch_reset()
        self.assertIn("not running", self.life.stopwatch_status()["say"])

    def test_pomodoro(self):
        self.assertTrue(self.life.pomodoro_start(2)["verified"])
        self.assertEqual(self.timers.list_timers()["count"], 3)
        self.assertFalse(self.life.pomodoro_start()["verified"])
        self.life.pomodoro_stop()
        self.assertEqual(self.timers.list_timers()["count"], 0)

    def test_pomodoro_rolls_back_when_the_board_is_full(self):
        for _ in range(18):
            self.timers.set_timer(60)
        self.assertFalse(self.life.pomodoro_start()["verified"])
        self.assertEqual(self.timers.list_timers()["count"], 18)

    def test_habit_streak(self):
        self.life.habit_add("Reading")
        for _ in range(3):
            self.life.habit_done("reading")
            self.now += timedelta(days=1)
        self.assertIn("streak 3, not done today", self.life.habit_list()["say"])
        self.now += timedelta(days=1)
        self.assertIn("streak 0", self.life.habit_list()["say"])

    def test_expenses(self):
        self.now = datetime(2026, 12, 1, 9)
        self.life.expense_add("100", "rent")
        self.now = datetime(2026, 12, 19, 9)
        self.life.expense_add("1,200.50", "food")
        self.assertIn("1,200.50", self.life.expense_total("today")["say"])
        self.assertIn("1,300.50", self.life.expense_total("month")["say"])
        self.assertIn("100", self.life.expense_total("month", "rent")["say"])
        for bad in ("abc", "-1", "nan", "1.001", "0"):
            self.assertFalse(self.life.expense_add(bad)["verified"], bad)

    def test_countdown(self):
        self.assertFalse(self.life.countdown_days("Eid")["verified"])
        self.life.countdown_save("Eid", "10 March 2027")
        self.assertIn("81 days until eid", self.life.countdown_days("Eid")["say"])
        self.life.countdown_save("trip", "january 2")
        self.assertIn("14 days", self.life.countdown_days("my trip")["say"])
        self.assertFalse(self.life.countdown_save("x", "someday")["verified"])
        approval = self.life.tools()["countdown_save"].approval
        self.assertTrue(approval({"name": "Eid", "date": "tomorrow"}))
        self.assertFalse(approval({"name": "new", "date": "tomorrow"}))

    def test_journal_and_shopping_persist(self):
        self.life.journal_add("Walked in the park")
        self.life.shopping_add("Milk")
        again = LifeSkills(self.folder, clock=lambda: self.now)
        self.assertIn("park", again.journal_today()["say"])
        self.assertIn("1 entries", again.journal_search("PARK")["say"])
        self.assertIn("Milk", again.shopping_read()["say"])
        self.assertTrue(again.shopping_remove("milk")["verified"])
        self.assertIn("empty", again.shopping_read()["say"])

    def test_snippets_and_secrets(self):
        self.life.snippet_save("address", "12 Main St")
        self.assertTrue(self.life.snippet_copy("Address")["verified"])
        self.clipboard.assert_called_once_with("12 Main St")
        for name, text in (("wifi password", "hello"), ("a", "my pin is 1234"), ("a", "4111 1111 1111 1111"),
                           ("a", "card 4111-1111-1111-1111 exp 12/29"), ("a", "Ab3dEfGh1jKlMn0p")):
            self.assertFalse(self.life.snippet_save(name, text)["verified"], text)
        self.assertEqual(self.life.snippet_list()["say"], "Saved snippets: address.")
        self.assertFalse(self.life.snippet_save("address", "other")["verified"])

    def test_damaged_file_is_kept(self):
        (self.folder / "shopping.json").write_text("{broken", "utf-8")
        self.life.shopping_add("eggs")
        self.assertEqual((self.folder / "shopping.bad").read_text("utf-8"), "{broken")

    def test_tools_match_their_functions(self):
        tools = self.life.tools()
        self.assertLessEqual(LifeSkills.ACTIONS, set(tools))
        for name, tool in tools.items():
            parameters = inspect.signature(tool.function).parameters
            self.assertEqual(set(parameters), set(tool.fields), name)
            required = {k for k, p in parameters.items() if p.default is p.empty}
            self.assertEqual(required, set(tool.required), name)
        for name, arguments in PHRASES.values():
            tools[name].validate(arguments)


if __name__ == "__main__":
    unittest.main()
