"""Spoken timers and alarms, with a fake clock and no real notifications or threads."""
import unittest
from datetime import datetime
from unittest.mock import MagicMock

from jarvis.agent.timer_commands import match_timer
from jarvis.tools.timers import TimerBoard

PHRASES = {
    "set a timer for 10 minutes": ("set_timer", {"seconds": 600, "label": ""}),
    "start a 5 minute timer for tea": ("set_timer", {"seconds": 300, "label": "tea"}),
    "timer for 1 hour and 30 minutes": ("set_timer", {"seconds": 5400, "label": ""}),
    "set an alarm for 7am": ("set_alarm", {"time": "07:00", "label": ""}),
    "wake me up at 6:30 a.m.": ("set_alarm", {"time": "06:30", "label": ""}),
    "remind me at 5pm to call mum": ("set_alarm", {"time": "17:00", "label": "call mum"}),
    "remind me to stretch at 14:15": ("set_alarm", {"time": "14:15", "label": "stretch"}),
    "set an alarm for 12 am": ("set_alarm", {"time": "00:00", "label": ""}),
    "what timers are running?": ("list_timers", {}),
    "cancel the timer": ("cancel_timer", {"number": 0}),
    "cancel timer 2": ("cancel_timer", {"number": 2}),
    "cancel all timers": ("cancel_timer", {"number": -1}),
}


class PhraseTests(unittest.TestCase):
    def test_everyday_phrases(self):
        for phrase, (tool, arguments) in PHRASES.items():
            with self.subTest(phrase=phrase):
                call = match_timer(phrase)
                self.assertEqual((call.name, call.arguments), (tool, arguments))

    def test_unclear_or_unrelated_requests_are_left_alone(self):
        for phrase in ("remind me to call in 10 minutes", "remind me at 5 to call mum", "set an alarm for 25:00",
                       "stop", "cancel reminder 2", "what is a timer"):
            with self.subTest(phrase=phrase):
                self.assertIsNone(match_timer(phrase))


class BoardTests(unittest.TestCase):
    def setUp(self):
        self.notify, self.threads = MagicMock(), []

        def factory(seconds, ring, args):
            thread = MagicMock(seconds=seconds, fire=lambda: ring(*args))
            self.threads.append(thread)
            return thread

        self.board = TimerBoard(self.notify, lambda: datetime(2026, 12, 18, 16, 0), factory)

    def test_a_timer_rings_once_and_leaves_the_list(self):
        self.board.set_timer(60, "tea")
        self.assertEqual(self.threads[0].seconds, 60)
        self.threads[0].fire()
        self.threads[0].fire()
        self.notify.assert_called_once_with("tea", "Jarvis timer")
        self.assertEqual(self.board.list_timers()["count"], 0)

    def test_a_past_clock_time_means_tomorrow(self):
        self.assertIn("tomorrow", self.board.set_alarm("15:00")["say"])
        self.assertEqual(self.threads[0].seconds, 23 * 3600)
        self.board.set_alarm("17:00")
        self.assertEqual(self.threads[1].seconds, 3600)

    def test_cancelling_needs_a_number_when_several_run(self):
        self.board.set_timer(60)
        self.board.set_timer(120)
        with self.assertRaisesRegex(ValueError, "which number"):
            self.board.cancel_timer()
        self.assertEqual(self.board.cancel_timer(1)["cancelled"], 1)
        self.threads[0].cancel.assert_called_once()
        self.assertEqual(self.board.cancel_timer()["cancelled"], 1)
        self.assertEqual(self.board.cancel_timer(9)["cancelled"], 0)

    def test_impossible_times_are_refused(self):
        for call in (lambda: self.board.set_timer(0), lambda: self.board.set_timer(90000),
                     lambda: self.board.set_alarm("7pm")):
            with self.assertRaises(ValueError):
                call()


if __name__ == "__main__":
    unittest.main()
