import tempfile
import unittest
from datetime import date, datetime, time
from pathlib import Path

from jarvis.agent.planner_commands import match_planner
from jarvis.tools.mail_drafts import MailDrafts, build_mailto
from jarvis.tools.planner import Planner
from jarvis.tools.planner_dates import parse_clock, parse_day, parse_minutes, parse_when
from jarvis.tools.planner_ics import occurrences, parse_ics, write_ics

NOW = datetime(2026, 12, 16, 9, 0)  # a Wednesday


class FakeReminders:
    def __init__(self):
        self.added, self.cancelled = [], []

    def add_reminder(self, message, due):
        self.added.append((message, due))
        return len(self.added)

    def cancel_reminder(self, number):
        self.cancelled.append(number)


class DateTests(unittest.TestCase):
    def test_days(self):
        today = NOW.date()
        self.assertEqual(parse_day("tomorrow", today), date(2026, 12, 17))
        self.assertEqual(parse_day("on friday", today), date(2026, 12, 18))
        self.assertEqual(parse_day("wednesday", today), date(2026, 12, 23))
        self.assertEqual(parse_day("in 3 days", today), date(2026, 12, 19))
        self.assertEqual(parse_day("2027-01-02", today), date(2027, 1, 2))
        self.assertIsNone(parse_day("buy milk", today))

    def test_clock_and_length(self):
        self.assertEqual(parse_clock("at 3 pm"), time(15))
        self.assertEqual(parse_clock("3:30pm"), time(15, 30))
        self.assertEqual(parse_clock("at 10"), time(10))
        self.assertEqual(parse_clock("14:05"), time(14, 5))
        self.assertIsNone(parse_clock("13 pm"))
        self.assertEqual(parse_minutes("for 1 hour"), 60)
        self.assertEqual(parse_minutes("45 minutes"), 45)
        self.assertEqual(parse_minutes("nothing", 30), 30)
        self.assertEqual(parse_when("friday at 3 pm", NOW), datetime(2026, 12, 18, 15))
        self.assertEqual(parse_when("at 8 am", NOW), datetime(2026, 12, 17, 8))


class IcsTests(unittest.TestCase):
    SAMPLE = ("BEGIN:VCALENDAR\r\nBEGIN:VEVENT\r\nSUMMARY:Stand\\, up\r\nDTSTART:20261216T090000\r\n"
              "DTEND:20261216T093000\r\nLOCATION:Room 1\r\nRRULE:FREQ=DAILY;COUNT=3\r\nEND:VEVENT\r\n"
              "BEGIN:VEVENT\r\nSUMMARY:Gym\r\nDTSTART:20261217T180000Z\r\nEND:VEVENT\r\n"
              "BEGIN:VEVENT\r\nSUMMARY:Holiday\r\nDTSTART;VALUE=DATE:20261225\r\nEND:VEVENT\r\nEND:VCALENDAR\r\n")

    def test_parse_and_round_trip(self):
        events = parse_ics(self.SAMPLE)
        self.assertEqual([e["title"] for e in events], ["Stand, up", "Gym", "Holiday"])
        self.assertEqual(events[0]["minutes"], 30)
        self.assertEqual(events[0]["place"], "Room 1")
        self.assertEqual(events[1]["minutes"], 60)
        self.assertTrue(events[2]["all_day"])
        again = parse_ics(write_ics(events))
        self.assertEqual([(e["title"], e["start"], e["minutes"]) for e in again],
                         [(e["title"], e["start"], e["minutes"]) for e in events])
        self.assertEqual(again[0]["rrule"]["count"], 3)

    def test_recurrence(self):
        daily = parse_ics(self.SAMPLE)[0]
        got = occurrences(daily, datetime(2026, 12, 1), datetime(2027, 1, 1))
        self.assertEqual([d.day for d in got], [16, 17, 18])
        weekly = {"start": "2026-12-14T10:00:00", "minutes": 30,
                  "rrule": {"freq": "WEEKLY", "interval": 1, "byday": [0, 2]}}
        got = occurrences(weekly, datetime(2026, 12, 14), datetime(2026, 12, 29))
        self.assertEqual([d.day for d in got], [14, 16, 21, 23, 28])


class PlannerTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.reminders = FakeReminders()
        self.planner = Planner(Path(self.tmp.name), self.reminders, clock=lambda: NOW)

    def tearDown(self):
        self.tmp.cleanup()

    def test_tasks(self):
        self.planner.add_task("buy milk")
        self.planner.add_task("call Ali", "friday", "high")
        self.assertEqual(len(self.reminders.added), 1)
        self.assertTrue(self.planner.list_tasks()["say"].startswith("You have 2 open tasks: call Ali"))
        self.planner.complete_task("milk")
        self.assertEqual(self.planner.list_tasks()["count"], 1)
        self.planner.delete_task("call ali")
        self.assertEqual(self.reminders.cancelled, [1])
        with self.assertRaises(ValueError):
            self.planner.complete_task("nothing here")

    def test_events_agenda_overlap(self):
        self.planner.add_event("dentist", "friday at 3 pm for 1 hour")
        self.assertEqual(self.reminders.added[0][0], "dentist at 15:00")
        self.assertEqual(self.reminders.added[0][1].replace(tzinfo=None), datetime(2026, 12, 18, 14, 50))
        clash = self.planner.add_event("call", "friday at 3:30 pm for 30 minutes")
        self.assertEqual(clash["overlaps"], ["dentist"])
        self.assertFalse(self.planner.agenda("friday", "3 pm")["free"])
        self.assertTrue(self.planner.agenda("friday", "5 pm")["free"])
        self.assertIn("dentist", self.planner.agenda("friday")["say"])
        self.assertIn("dentist", self.planner.next_event()["say"])
        self.assertIn("2 events", self.planner.week_summary()["say"])

    def test_ics_import_export(self):
        source = Path(self.tmp.name) / "in.ics"
        source.write_text(IcsTests.SAMPLE, "utf-8")
        self.assertEqual(self.planner.import_ics(str(source))["added"], 3)
        self.assertEqual(self.planner.import_ics(str(source))["added"], 0)
        out = Path(self.tmp.name) / "out.ics"
        self.assertEqual(self.planner.export_ics(str(out))["count"], 3)
        self.assertIn("SUMMARY:Stand\\, up", out.read_text("utf-8"))
        with self.assertRaises(ValueError):
            self.planner.import_ics(str(Path(self.tmp.name) / "x.txt"))
        with self.assertRaises(ValueError):
            self.planner.export_ics(str(Path(self.tmp.name) / "x.exe"))


class MailTests(unittest.TestCase):
    def test_mailto(self):
        url = build_mailto("ali@example.com", "The report", "Hi Ali,\nsee you & bye")
        self.assertEqual(url, "mailto:ali@example.com?subject=The%20report&body=Hi%20Ali%2C%0Asee%20you%20%26%20bye")

    def test_refusals(self):
        for bad in ("ali", "a@b", "a b@c.com", "a@c.com\nbcc:x@y.com", "a@c.com?cc=x@y.com", ""):
            with self.assertRaises(ValueError, msg=bad):
                build_mailto(bad)
        with self.assertRaises(ValueError):
            build_mailto("a@c.com", "s", "x" * 3000)

    def test_opens_only_the_link(self):
        opened = []
        MailDrafts(opened.append).draft_email("ali@example.com", "Hi", "Body")
        self.assertEqual(len(opened), 1)
        self.assertTrue(opened[0].startswith("mailto:ali@example.com?"))


class CommandTests(unittest.TestCase):
    def args(self, text):
        call = match_planner(text)
        return (call.name, call.arguments) if call else None

    def test_phrases(self):
        self.assertEqual(self.args("add a task buy milk"), ("add_task", {"title": "buy milk", "due": ""}))
        self.assertEqual(self.args("add task call Ali due Friday"),
                         ("add_task", {"title": "call Ali", "due": "Friday"}))
        self.assertEqual(self.args("what are my tasks")[0], "list_tasks")
        self.assertEqual(self.args("mark buy milk done"), ("complete_task", {"title": "buy milk"}))
        self.assertEqual(self.args("what's on tomorrow"), ("agenda", {"day": "tomorrow"}))
        self.assertEqual(self.args("what's my next meeting")[0], "next_event")
        self.assertEqual(self.args("add event dentist on Friday at 3 pm for 1 hour"),
                         ("add_event", {"title": "dentist", "when": "on Friday at 3 pm for 1 hour"}))
        self.assertEqual(self.args("am I free tomorrow at 10"),
                         ("agenda", {"day": "tomorrow at 10", "at": "tomorrow at 10"}))
        self.assertEqual(self.args("import calendar from D:\\cal\\me.ics"), ("import_ics", {"path": "D:\\cal\\me.ics"}))
        self.assertEqual(self.args("export my calendar"), ("export_ics", {"path": ""}))
        self.assertEqual(self.args("draft an email to ali@example.com about the report saying please review"),
                         ("draft_email", {"to": "ali@example.com", "subject": "the report", "body": "please review"}))

    def test_leaves_reminders_and_timers(self):
        for text in ("remind me to stretch in 10 minutes", "list reminders", "set a timer for 5 minutes",
                     "open google calendar", "what time is it"):
            self.assertIsNone(match_planner(text), text)


if __name__ == "__main__":
    unittest.main()
