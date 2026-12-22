"""Persistent personal commands and due reminder behavior."""
import tempfile
import unittest
from datetime import UTC, datetime, timedelta
from pathlib import Path

from jarvis.agent.personal import handle_personal
from jarvis.storage.store import Store


class PersonalTests(unittest.TestCase):
    def setUp(self):
        self.directory = tempfile.TemporaryDirectory()
        self.store = Store(Path(self.directory.name))
        self.now = datetime(2026, 12, 15, 10, 0, tzinfo=UTC)

    def tearDown(self):
        self.directory.cleanup()

    def test_memory_is_explicit_and_persistent(self):
        self.assertEqual(handle_personal("remember that I prefer tea", self.store, self.now),
                         "Remembered: I prefer tea")
        reopened = Store(Path(self.directory.name))
        self.assertEqual(reopened.memories("tea"), ["I prefer tea"])
        self.assertEqual(handle_personal("forget that I prefer tea", reopened, self.now), "Forgotten.")
        self.assertEqual(reopened.memories(), [])

    def test_temporary_fact_retains_expiry_through_correction_and_restart(self):
        answer = handle_personal("remember for 5 minutes that blue orchid", self.store)
        self.assertIn("expires", answer)
        self.assertTrue(self.store.correct("blue orchid", "green orchid"))
        reopened = Store(Path(self.directory.name))
        self.assertEqual(reopened.recall("orchid"), ["green orchid"])
        self.assertEqual(reopened.vectors.count("fact"), 0)
        with reopened.session() as db:
            db.execute("UPDATE memories SET expires = 0 WHERE expires IS NOT NULL")
        self.assertEqual(reopened.recall("orchid"), [])

    def test_temporary_fact_does_not_shorten_permanent_retention(self):
        self.store.remember("green orchid")
        self.assertIn("permanent", handle_personal("remember for 2 hours that green orchid", self.store))
        self.assertEqual(self.store.memories(), ["green orchid"])

    def test_reminder_due_once_and_survives_restart(self):
        self.assertIn("Reminder 1 set", handle_personal("remind me to stretch in 10 minutes", self.store, self.now))
        reopened = Store(Path(self.directory.name))
        self.assertEqual(reopened.due_reminders(self.now + timedelta(minutes=9)), [])
        self.assertEqual(reopened.due_reminders(self.now + timedelta(minutes=10)), [(1, "stretch")])
        reopened.mark_reminder_delivered(1, self.now + timedelta(minutes=10))
        self.assertEqual(reopened.due_reminders(self.now + timedelta(hours=1)), [])

    def test_ambiguous_reminder_asks_for_time(self):
        self.assertIn("Give a time", handle_personal("remind me to call", self.store, self.now))
        self.assertEqual(self.store.pending_reminders(), [])

    def test_timer_and_daily_briefing(self):
        self.assertIn("Reminder 1 set", handle_personal("set a timer for 30 seconds", self.store, self.now))
        briefing = handle_personal("morning briefing", self.store, self.now)
        self.assertIn("Tuesday, 15 December 2026", briefing)
        self.assertIn("Timer at 10:00", briefing)

    def test_daily_briefing_opt_in_and_once_per_morning(self):
        self.assertFalse(self.store.briefing_enabled())
        self.store.set_briefing_enabled(True)
        reopened = Store(Path(self.directory.name))
        self.assertTrue(reopened.briefing_enabled())
        self.assertFalse(reopened.claim_daily_briefing(self.now.replace(hour=8)))
        self.assertTrue(reopened.claim_daily_briefing(self.now))
        self.assertFalse(self.store.claim_daily_briefing(self.now + timedelta(minutes=1)))
        self.assertTrue(self.store.claim_daily_briefing(self.now + timedelta(days=1)))

    def test_local_wall_time_reminder_is_stored_in_utc(self):
        reply = handle_personal("remind me to call at 2026-12-16 09:00", self.store, self.now)
        self.assertIn("Reminder 1 set", reply)
        self.assertEqual(self.store.pending_reminders()[0][1], "call")
