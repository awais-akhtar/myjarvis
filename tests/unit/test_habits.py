import tempfile
import unittest
from datetime import datetime, timedelta
from pathlib import Path

from jarvis.agent.habits import Habits, opened
from jarvis.agent.proactive import Proactive
from jarvis.agent.proactive_commands import match_proactive

NINE = datetime(2026, 3, 10, 9, 15)
QUIET = {"battery": lambda: None, "disk": lambda: 300.0}


def history(name, days, hour=9):
    habits = Habits()
    for back in days:
        habits.add(name, NINE.replace(hour=hour) - timedelta(days=back))
    return habits


class HabitTests(unittest.TestCase):
    def test_only_the_app_name_or_the_host_is_kept(self):
        self.assertEqual(opened("open_app", {"app": " Chrome "}), "chrome")
        url = "https://me:secret@www.Example.com:8443/inbox?q=salary#x"
        self.assertEqual(opened("open_url", {"url": url}), "example.com")
        self.assertEqual(opened("browse", {"url": "youtube.com/watch?v=1", "actions": "[]"}), "youtube.com")
        self.assertEqual(opened("open_app", {"app": r"C:\Users\me\tax.xlsx"}), "")
        self.assertEqual(opened("open_item", {"name": "tax"}), "")
        self.assertEqual(opened("open_url", {"url": "http://["}), "")

    def test_three_days_at_the_same_hour_make_a_habit(self):
        self.assertEqual(history("chrome", [1, 2]).usual(NINE), [])
        self.assertEqual(history("chrome", [1, 2, 3]).usual(NINE), ["chrome"])
        self.assertEqual(history("chrome", [1, 2, 3], hour=14).usual(NINE), [])

    def test_an_occasional_app_and_one_already_opened_today_are_not_offered(self):
        habits = history("word", range(1, 9))
        for back in (1, 2, 3):
            habits.add("paint", NINE - timedelta(days=back))
        self.assertEqual(habits.usual(NINE), ["word"])
        habits.add("word", NINE - timedelta(hours=2))
        self.assertEqual(habits.usual(NINE), [])

    def test_old_records_are_dropped(self):
        habits = history("chrome", [40, 41, 42])
        self.assertEqual(habits.usual(NINE), [])
        habits.add("word", NINE)
        self.assertEqual(list(habits.saved()), ["word"])

    def test_learning_follows_the_tips_switch_and_survives_a_restart(self):
        now, sent = [NINE - timedelta(days=4)], []
        with tempfile.TemporaryDirectory() as tmp:
            def start():
                return Proactive(sent.append, lambda: now[0], Path(tmp), QUIET, idle=lambda: 60.0)
            tips = start()
            tips.note("open_app", {"app": "chrome"})
            self.assertEqual(tips.habits.saved(), {})  # off, so nothing is learned
            tips.proactive_tips("on")
            for _ in range(3):
                now[0] += timedelta(days=1)
                tips.note("open_app", {"app": "chrome"})
            now[0] = NINE
            tips = start()
            self.assertIn("chrome", tips.proactive_tips("usual")["summary"])
            self.assertEqual(tips.tick(), ["You usually open chrome around now. Say open chrome if you want it."])
            tips.proactive_tips("forget")
            self.assertEqual(start().habits.saved(), {})

    def test_spoken_questions(self):
        for said, action in (("what do I usually open now?", "usual"), ("what do i normally do", "usual"),
                             ("forget my habits", "forget")):
            self.assertEqual(match_proactive(said).arguments, {"action": action})
        self.assertIsNone(match_proactive("what do i usually open a jar with"))


if __name__ == "__main__":
    unittest.main()
