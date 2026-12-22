"""Things a person keeps track of: logs, lists, reminders and checklists, in a temporary folder with a fake clock."""

import json
import re
import tempfile
import threading
import time
import unittest
import unittest.mock
from datetime import date, datetime, timedelta
from pathlib import Path

from jarvis.tools.skills_tracker import KINDS, MAX_PER_LIST, MAX_TEXT, NUMBERS, SUMMARY_NAMES, Ledger, TrackerSkills

START = datetime(2026, 12, 21, 9, 30)  # a Monday morning
SECRETS = (
    "my password is hunter2",
    "Passwords for the bank: hunter2",
    "PIN 4821",
    "the pin number is 4821",
    "card 4111 1111 1111 1111",
    "4111-1111-1111-1111",
    "4111111111111111",
    "cvv 123",
    "my ssn 123-45-6789",
    "api key abc123",
    "Aa1Bb2Cc3Dd4Ee5Ff6",
    "sk-abcdefgh12345678",
    "Bearer abcdefghij1234567",
    "recovery phrase: apple pear",
)
LOOKS_ONLY_LIKE_A_KEY = ("Aa1Bb2Cc3Dd4Ee5Ff6", "sk-abcdefgh12345678", "Bearer abcdefghij1234567")
# said in a review: these were stored, or refused for no reason
MUST_BE_REFUSED = (
    "p@ssw0rd",
    "Pa55w0rd!",
    "login p@ssw0rd",
    "login hunter2",
    "my login is bob hunter2",
    "login: bob / hunter2",
    "wifi key is Xk29dkQ1",
    "alarm code is 9981",
    "door code 1234#",
    "4111.1111.1111.1111",
    "123-45-6789",
    "account number 12345678",
    "routing 021000021",
    "passport number 123456789",
    "correct horse battery staple",
)
MUST_BE_STORED = (
    "ISBN 9780141036144",
    "Buy a pin for the board",
    "Secret Santa on Friday",
    "call 0044 7911 123456",
    "email John.Smith92@gmail.com",
    "fix the login bug",
    "pick up the tokens from Tom",
)
ODD_VALUES = (
    "",
    " ",
    "-1",
    "0",
    "1e999",
    "nan",
    "inf",
    "9" * 400,
    "9" * 12,
    "\ud83d",
    "\U0001f600",
    "x" * 10000,
    "\u0663",
    "None",
    "2026-13-45",
    "99999999",
    "-99999999",
    "12:99",
    "a,b;c and d\n e",
)


def run_with_timeout(function, seconds=15.0):
    box = {}

    def work():
        try:
            box["value"] = function()
        except BaseException as error:  # noqa: BLE001 - re-raised below
            box["error"] = error

    thread = threading.Thread(target=work, daemon=True)
    thread.start()
    thread.join(seconds)
    if thread.is_alive():
        raise AssertionError("call did not finish in time")
    if "error" in box:
        raise box["error"]
    return box["value"]


class Clock:
    def __init__(self, start=START):
        self.value = start

    def __call__(self):
        return self.value

    def advance(self, **delta):
        self.value += timedelta(**delta)


class TrackerCase(unittest.TestCase):
    def setUp(self):
        self._folder = tempfile.TemporaryDirectory()
        self.addCleanup(self._folder.cleanup)
        self.folder = Path(self._folder.name)
        self.clock = Clock()
        self.skills = TrackerSkills(self.folder, now=self.clock)
        self.tools = self.skills.tools()

    @property
    def ledger_file(self) -> Path:
        return self.folder / "daily_ledger.json"

    def say(self, name, /, *args, **kwargs):
        reply = self.tools[name].function(*args, **kwargs)
        self.assertIsInstance(reply["say"], str)
        self.assertIsInstance(reply["verified"], bool)
        return reply["say"]

    def nothing(self, name, /, *args, **kwargs):
        """A lookup that found nothing: an honest answer, not a failure, so a chain of orders goes on."""
        reply = self.tools[name].function(*args, **kwargs)
        self.assertTrue(reply["verified"], reply["say"])
        return reply["say"]

    def refused(self, name, /, *args, **kwargs):
        reply = self.tools[name].function(*args, **kwargs)
        self.assertFalse(reply["verified"], reply["say"])
        return reply["say"]

    def stored(self) -> dict:
        return json.loads(self.ledger_file.read_text(encoding="utf-8"))


class NumberLogTests(TrackerCase):
    def test_water_defaults_to_a_glass_and_adds_up_today(self):
        self.assertEqual(self.say("water_log"), "Logged 250 ml for water. That makes 250 ml today.")
        self.assertEqual(self.say("water_log", "500"), "Logged 500 ml for water. That makes 750 ml today.")
        self.assertEqual(self.say("water_log", ""), "Logged 250 ml for water. That makes 1,000 ml today.")
        self.assertEqual(self.say("water_today"), "You have logged 1,000 ml of water today.")

    def test_yesterdays_water_is_not_today(self):
        self.say("water_log", "700")
        self.clock.advance(days=1)
        self.assertEqual(self.say("water_log", "300"), "Logged 300 ml for water. That makes 300 ml today.")
        self.assertEqual(self.say("water_today"), "You have logged 300 ml of water today.")
        self.assertEqual(self.say("water_today", "2"), "You have logged 1,000 ml of water in the last 2 days.")

    def test_midnight_boundaries(self):
        self.clock.value = datetime(2026, 12, 21, 23, 59, 59)
        self.say("water_log", "100")
        self.clock.value = datetime(2026, 12, 22, 0, 0, 1)
        self.assertIn("no water logged", self.say("water_today"))
        self.assertIn("100 ml", self.say("water_today", "2"))

    def test_sleep_average(self):
        self.say("sleep_log", "7")
        self.clock.advance(days=1)
        self.say("sleep_log", "8")
        self.assertEqual(self.say("sleep_average"), "Your sleep averaged 7.5 hours over 2 entries in the last 7 days.")
        self.assertEqual(self.say("sleep_average", "1"), "Your sleep averaged 8 hours over 1 entry today.")

    def test_sleep_and_mood_ranges(self):
        for name, value in (
            ("sleep_log", "25"),
            ("sleep_log", "-1"),
            ("mood_log", "0"),
            ("mood_log", "11"),
            ("mood_log", "-3"),
            ("weight_log", "-70"),
            ("steps_log", "-5"),
        ):
            with self.assertRaises(ValueError, msg=f"{name} {value}"):
                self.tools[name].function(value)
        self.assertEqual(self.say("sleep_log", "24"), "Logged 24 hours for sleep.")
        self.assertEqual(self.say("sleep_log", "0"), "Logged 0 hours for sleep.")
        self.assertEqual(self.say("mood_log", "10"), "Logged 10 out of 10 for mood.")
        self.assertEqual(self.say("mood_log", "1", "rough day"), "Logged 1 out of 10 for mood.")
        self.assertEqual(self.stored()["mood"][-1]["note"], "rough day")

    def test_a_value_is_needed_unless_there_is_a_default(self):
        for name in ("sleep_log", "weight_log", "steps_log", "mood_log", "calorie_log", "exercise_log"):
            with self.assertRaises(ValueError, msg=name):
                self.tools[name].function()
            with self.assertRaises(ValueError, msg=name):
                self.tools[name].function("lots")
        self.assertEqual(self.tools["water_log"].required, ())
        self.assertEqual(self.tools["sleep_log"].required, ("value",))

    def test_weight_trend(self):
        self.say("weight_log", "80")
        self.clock.advance(days=10)
        self.say("weight_log", "79.5")
        self.clock.advance(days=10)
        self.say("weight_log", "78")
        self.assertEqual(
            self.say("weight_trend"),
            "Your weight went from 80 to 78 kg, a change of -2, over 3 entries since 21 December.",
        )
        self.assertIn(
            "from 79.5 to 78 kg, a change of -1.5, over 2 entries since 31 December", self.say("weight_trend", "15")
        )

    def test_weight_trend_forgets_entries_older_than_ninety_days(self):
        self.say("weight_log", "90")
        self.clock.advance(days=91)
        self.assertIn("no weight logged", self.say("weight_trend"))
        self.say("weight_log", "85")
        self.assertIn("from 85 to 85 kg, a change of 0, over 1 entry", self.say("weight_trend"))
        self.assertIn("from 90 to 85 kg", self.say("weight_trend", "100"))

    def test_steps_calories_exercise_and_mood_summaries(self):
        self.say("steps_log", "8000")
        self.clock.advance(days=1)
        self.say("steps_log", "4,500")
        self.assertEqual(self.say("steps_week"), "You have logged 12,500 steps in the last 7 days.")
        self.say("calorie_log", "2100")
        self.say("calorie_log", "300", "snack")
        self.assertEqual(self.say("calorie_today"), "You have logged 2,400 kcal of calories today.")
        self.say("exercise_log", "30")
        self.assertEqual(self.say("exercise_week"), "You have logged 30 minutes of exercise in the last 7 days.")
        self.say("mood_log", "6")
        self.say("mood_log", "8")
        self.assertEqual(self.say("mood_summary"), "Your mood averaged 7 out of 10 over 2 entries in the last 7 days.")

    def test_a_week_is_seven_days_including_today(self):
        for back in range(9):
            self.clock.value = START - timedelta(days=back)
            self.say("steps_log", "1000")
        self.clock.value = START
        self.assertIn("7,000 steps in the last 7 days", self.say("steps_week"))  # today and six days before
        self.assertIn("9,000 steps in the last 9 days", self.say("steps_week", "9"))
        self.assertIn("1,000 steps today", self.say("steps_week", "1"))
        self.assertIn("1,000 steps today", self.say("steps_week", "0"))
        self.assertIn("1,000 steps today", self.say("steps_week", "-5"))

    def test_summary_days_are_clamped_and_checked(self):
        self.say("steps_log", "1000")
        self.assertIn("1,000 steps in the last 36500 days", self.say("steps_week", "99999999"))
        with self.assertRaises(ValueError):
            self.tools["steps_week"].function("many")
        with self.assertRaises(ValueError):
            self.tools["steps_week"].function("9" * 400)

    def test_numbers_are_read_like_speech(self):
        self.assertEqual(self.say("steps_log", "$1,200"), "Logged 1,200 steps for steps.")
        self.assertEqual(self.say("water_log", "twenty"), "Logged 20 ml for water. That makes 20 ml today.")
        self.assertEqual(self.say("weight_log", "70.25 kg"), "Logged 70.25 kg for weight.")

    def test_huge_numbers_are_refused_not_stored_as_infinity(self):
        with self.assertRaises(ValueError):
            self.tools["steps_log"].function("9" * 400)
        self.assertFalse(self.ledger_file.exists())

    def test_every_number_series_has_a_log_and_a_summary(self):
        for kind in NUMBERS:
            self.assertIn(f"{kind}_log", self.tools)
            self.assertIn(SUMMARY_NAMES[kind], self.tools)
        self.assertEqual(set(SUMMARY_NAMES), set(NUMBERS))


class ListTests(TrackerCase):
    def test_saved_lines(self):
        for name, fields, expected in (
            ("note_add", {"text": "buy milk"}, "Saved a quick note: buy milk."),
            (
                "contact_add",
                {"name": "Bob", "phone": "0300 1234567", "email": "bob@x.com", "detail": "plumber"},
                "Saved a contact's details: Bob: 0300 1234567 bob@x.com plumber.",
            ),
            ("contact_add", {"name": "Ann"}, "Saved a contact's details: Ann."),
            (
                "birthday_add",
                {"name": "Ann", "date": "14th March 1990"},
                "Saved a birthday or anniversary: Ann, 14 March.",
            ),
            (
                "subscription_add",
                {"name": "Netflix", "amount": "$15", "period": "Monthly"},
                "Saved a subscription: Netflix, 15.00 monthly.",
            ),
            ("subscription_add", {"name": "Gym", "amount": "300"}, "Saved a subscription: Gym, 300.00 monthly."),
            (
                "bill_add",
                {"name": "Rent", "amount": "1,200", "due_day": "1"},
                "Saved a bill: Rent, 1,200.00, due on day 1 of the month.",
            ),
            (
                "warranty_add",
                {"item": "TV", "expires": "1 June 2027"},
                "Saved a warranty: TV, covered until 01 June 2027.",
            ),
            (
                "inventory_add",
                {"item": "batteries", "place": "kitchen drawer", "quantity": "3"},
                "Saved something kept at home: 3 batteries in kitchen drawer.",
            ),
            (
                "bookmark_add",
                {"name": "Docs", "url": "https://docs.python.org/3/"},
                "Saved a web address: Docs: https://docs.python.org/3/.",
            ),
            ("gratitude_add", {"text": "sunny morning"}, "Saved something to be grateful for: sunny morning."),
            (
                "car_add",
                {"text": "oil change", "odometer": "45,000 km"},
                "Saved a car service or fuel entry: oil change 45,000 km.",
            ),
            (
                "lend_add",
                {"who": "Sam", "what": "drill", "direction": "lent"},
                "Saved something lent or borrowed: drill lent to Sam.",
            ),
            (
                "lend_add",
                {"who": "Zoe", "what": "ladder", "direction": "borrowed"},
                "Saved something lent or borrowed: ladder borrowed from Zoe.",
            ),
            (
                "lend_add",
                {"who": "Max", "what": "book", "direction": ""},
                "Saved something lent or borrowed: book lent to Max.",
            ),
        ):
            self.assertEqual(self.say(name, **fields), expected)

    def test_the_first_field_is_required(self):
        for kind, (fields, _, _) in KINDS.items():
            tool = self.tools[f"{kind}_add"]
            needed = {"birthday": 2, "subscription": 2, "bill": 3, "warranty": 2}.get(kind, 1)
            self.assertEqual(tool.required, fields[:needed])
            with self.assertRaises(ValueError, msg=kind):
                tool.function(**{fields[0]: ""})
            with self.assertRaises(ValueError, msg=kind):
                tool.function(**{fields[0]: "   "})

    def test_find_newest_first_and_at_most_five(self):
        for n in range(1, 8):
            self.say("note_add", text=f"item number {n}")
        said = self.say("note_find", "")
        self.assertTrue(
            said.startswith("7 found: item number 7; item number 6; item number 5; item number 4; item number 3.")
        )
        self.assertEqual(self.say("note_find"), said)
        self.assertEqual(self.say("note_find", "number 3"), "1 found: item number 3.")
        self.assertEqual(
            self.say("note_find", "the item of my number 3"), "1 found: item number 3."
        )  # filler words ignored

    def test_find_with_nothing_to_find(self):
        self.assertEqual(self.say("note_find"), "You have no note entries yet.")
        self.say("note_add", text="buy milk")
        self.assertEqual(self.say("note_find", "bread"), "I have no note entries matching that.")
        self.assertEqual(
            self.say("note_find", "milk bread"), "I have no note entries matching that."
        )  # every word must match
        self.assertEqual(self.say("note_find", "MILK"), "1 found: buy milk.")
        self.assertIn("1 found", self.say("note_find", "the"))  # only filler words means show everything

    def test_find_works_for_every_kind(self):
        for kind in KINDS:
            self.assertEqual(self.say(f"{kind}_find"), f"You have no {kind} entries yet.")
            self.assertEqual(self.say(f"{kind}_find", "zzz"), f"I have no {kind} entries matching that.")

    def test_contact_and_inventory_search_across_fields(self):
        self.say("contact_add", name="Bob", phone="0300 1234567", email="bob@x.com", detail="plumber")
        self.say("contact_add", name="Cara", phone="0400 7654321", detail="dentist")
        self.assertEqual(self.say("contact_find", "plumber"), "1 found: Bob: 0300 1234567 bob@x.com plumber.")
        self.assertEqual(self.say("contact_find", "7654321"), "1 found: Cara: 0400 7654321 dentist.")
        self.say("inventory_add", item="passport photos", place="desk", quantity="4")
        self.assertEqual(self.say("inventory_find", "photos"), "1 found: 4 passport photos in desk.")

    def test_secret_names_in_text_that_only_resemble_secrets_are_fine(self):
        self.assertEqual(
            self.say("note_add", text="pick up the tokens from Tom"), "Saved a quick note: pick up the tokens from Tom."
        )
        self.assertIn("passport", self.say("note_add", text="renew the passport"))
        self.assertIn("Pinterest", self.say("note_add", text="Pinterest board for the kitchen"))
        self.assertIn("2026", self.say("note_add", text="dentist on 12/03/2026 at 14:30, call 0300 123 4567"))

    def test_text_is_tidied_and_capped(self):
        self.assertEqual(
            self.say("note_add", text="  two   spaces\n\tand a tab  "), "Saved a quick note: two spaces and a tab."
        )
        self.say("note_add", text="y" * 1000)
        self.assertEqual(len(self.stored()["note"][-1]["text"]), MAX_TEXT)

    def test_unicode_round_trips_through_the_file(self):
        self.say("note_add", text="caf\u00e9 \u4e2d\u6587 \U0001f600 \u0627\u0644\u0639\u0631\u0628\u064a\u0629")
        text = self.ledger_file.read_text(encoding="utf-8")
        self.assertIn("\u4e2d\u6587", text)  # kept as text, not escaped
        again = TrackerSkills(self.folder, now=self.clock).tools()
        self.assertIn("caf\u00e9 \u4e2d\u6587 \U0001f600", again["note_find"].function("")["say"])

    def test_a_lone_surrogate_is_replaced_not_a_crash(self):
        self.assertEqual(self.say("note_add", text="half \ud83d emoji"), "Saved a quick note: half ? emoji.")
        self.say("checklist_make", name="s\ud83d", items="a\ud83d, b")
        self.say("plant_water", "fern\ud83d")
        self.say("medication_log", "med\ud83d", "1\ud83d")
        self.ledger_file.read_text(encoding="utf-8")

    def test_bookmarks_keep_long_addresses_but_not_ones_carrying_keys(self):
        self.assertIn(
            "Saved a web address", self.say("bookmark_add", name="x", url="https://example.com/Page1AbCdEfGhIj")
        )
        self.assertIn(
            "Saved",
            self.say(
                "bookmark_add",
                name="doc",
                url="https://docs.google.com/document/d/1AbCdEfGhIjKlMnOpQrStUvWxYz0123456789/edit",
            ),
        )
        self.assertIn("Saved", self.say("bookmark_add", name="w", url="www.example.com/AbC123dEf456GhI789"))
        for url in (
            "https://example.com/?token=abc123",
            "https://x.com/?api key=1",
            "https://x.com/sk-abcdefgh12345678",
            "https://example.com/?password=hunter2",
            "https://x.com/AKIAABCDEFGHIJKLMNOP",
        ):
            with self.assertRaises(ValueError, msg=url):
                self.tools["bookmark_add"].function(name="x", url=url)
        for notaurl in ("Aa1Bb2Cc3Dd4Ee5Ff6", "sk-abcdefgh12345678"):
            with self.assertRaises(ValueError, msg=notaurl):
                self.tools["bookmark_add"].function(name="x", url=notaurl)


class BirthdayTests(TrackerCase):
    def test_birthdays_and_next_up(self):
        for name, day in (
            ("Ann", "5 january"),
            ("Bob", "21 december"),
            ("Cy", "22 december 1990"),
            ("Dee", "15 June 2001"),
        ):
            self.say("birthday_add", name=name, date=day)
        self.assertEqual(
            self.say("birthday_next"),
            "Next up: Bob on 21 December - today; Cy on 22 December, in 1 day; Ann on 05 January, in 15 days.",
        )
        self.assertEqual(self.say("birthday_next", "1"), "Next up: Bob on 21 December - today.")
        self.assertIn("Dee on 15 June, in 176 days", self.say("birthday_next", "10"))
        self.assertEqual((date(2027, 6, 15) - date(2026, 12, 21)).days, 176)
        self.assertIn("Bob on 21 December - today", self.say("birthday_next", "0"))  # at least one

    def test_year_wrap_and_find(self):
        self.say("birthday_add", name="Ann", date="5 january")
        self.assertEqual(self.say("birthday_find", "ann"), "1 found: Ann, 5 January.")
        self.assertIn("Ann on 05 January, in 15 days", self.say("birthday_next"))
        self.clock.value = datetime(2027, 1, 5, 8, 0)
        self.assertIn("Ann on 05 January - today", self.say("birthday_next"))
        self.clock.value = datetime(2027, 1, 6, 8, 0)
        self.assertIn(f"in {(date(2028, 1, 5) - date(2027, 1, 6)).days} days", self.say("birthday_next"))

    def test_leap_day_birthday_can_be_saved_in_any_year(self):
        self.assertEqual(
            self.say("birthday_add", name="Leo", date="29 February"),
            "Saved a birthday or anniversary: Leo, 29 February.",
        )
        self.assertTrue(self.say("birthday_add", name="Mia", date="29 february 2000").endswith("Mia, 29 February."))
        in_days = (date(2027, 2, 28) - date(2026, 12, 21)).days  # no 29th in 2027, so the 28th
        self.assertIn(f"on 28 February, in {in_days} days", self.say("birthday_next"))
        self.clock.value = datetime(2027, 12, 21, 9, 0)
        self.assertIn(
            f"on 29 February, in {(date(2028, 2, 29) - date(2027, 12, 21)).days} days", self.say("birthday_next")
        )

    def test_impossible_dates_are_value_errors(self):
        for text in ("31 april", "30 february", "32 march", "", "someday", "\ud83d", "0 may"):
            with self.assertRaises(ValueError, msg=text):
                self.tools["birthday_add"].function(name="Ann", date=text)

    def test_no_birthdays(self):
        self.assertEqual(self.say("birthday_next"), "You have no birthdays saved.")
        with self.assertRaises(ValueError):
            self.tools["birthday_next"].function("lots")


class MoneyListTests(TrackerCase):
    def test_subscription_total_across_periods(self):
        self.assertEqual(self.say("subscription_total"), "You have no subscriptions saved.")
        self.say("subscription_add", name="Paper", amount="10", period="weekly")  # 10 * 52 / 12 a month
        self.say("subscription_add", name="Music", amount="15", period="monthly")
        self.say("subscription_add", name="Cloud", amount="120", period="yearly")
        monthly = 10 * 52 / 12 + 15 + 120 / 12
        self.assertEqual(
            self.say("subscription_total"),
            f"3 subscriptions cost about {monthly:,.2f} a month, {monthly * 12:,.2f} a year.",
        )
        self.assertIn("68.33 a month, 820.00 a year", self.say("subscription_total"))

    def test_one_subscription_reads_naturally(self):
        self.say("subscription_add", name="Music", amount="15")
        self.assertEqual(self.say("subscription_total"), "1 subscription costs about 15.00 a month, 180.00 a year.")

    def test_every_period_name(self):
        for period, factor in (
            ("weekly", 52 / 12),
            ("week", 52 / 12),
            ("monthly", 1),
            ("month", 1),
            ("yearly", 1 / 12),
            ("year", 1 / 12),
            ("annual", 1 / 12),
            ("annually", 1 / 12),
        ):
            tools = TrackerSkills(tempfile.mkdtemp(), now=self.clock).tools()
            tools["subscription_add"].function(name="x", amount="12", period=period)
            self.assertIn(f"{12 * factor:,.2f} a month", tools["subscription_total"].function()["say"], period)

    def test_bad_subscriptions(self):
        for fields in (
            {"name": "x", "amount": "5", "period": "daily"},
            {"name": "x", "amount": "lots"},
            {"name": "x", "amount": ""},
        ):
            with self.assertRaises(ValueError, msg=str(fields)):
                self.tools["subscription_add"].function(**fields)

    def test_bills_due(self):
        self.say("bill_add", name="Rent", amount="1200", due_day="25")
        self.say("bill_add", name="Phone", amount="30", due_day="21")
        self.say("bill_add", name="Water", amount="40", due_day="20")
        self.say("bill_add", name="Gas", amount="50", due_day="2")
        self.assertEqual(
            self.say("bill_due"), "Due in the next 7 days: Phone 30.00 on 21 December; Rent 1,200.00 on 25 December."
        )
        self.assertIn("Gas 50.00 on 02 January", self.say("bill_due", "14"))
        self.assertIn("Water 40.00 on 20 January", self.say("bill_due", "30"))
        self.assertEqual(self.say("bill_due", "0"), "Due in the next 0 days: Phone 30.00 on 21 December.")
        self.assertEqual(self.say("bill_due", "-3"), "Due in the next 0 days: Phone 30.00 on 21 December.")

    def test_bill_due_wraps_the_year(self):
        self.say("bill_add", name="Gas", amount="50", due_day="2")
        self.clock.value = datetime(2026, 12, 28, 8, 0)
        self.assertEqual(self.say("bill_due"), "Due in the next 7 days: Gas 50.00 on 02 January.")

    def test_a_bill_due_on_the_31st_falls_on_the_last_day_of_short_months(self):
        self.say("bill_add", name="Rent", amount="1000", due_day="31")
        for today, expected in (
            (datetime(2026, 4, 25), "30 April"),
            (datetime(2026, 2, 25), "28 February"),
            (datetime(2028, 2, 25), "29 February"),
            (datetime(2026, 1, 28), "31 January"),
            (datetime(2026, 11, 28), "30 November"),
        ):
            self.clock.value = today
            self.assertIn(f"Rent 1,000.00 on {expected}", self.say("bill_due", "10"), today)
        self.clock.value = datetime(2026, 4, 1)
        self.assertIn("No saved bills fall due", self.say("bill_due", "10"))

    def test_bill_day_range(self):
        for day in ("0", "32", "-1", "", "first"):
            with self.assertRaises(ValueError, msg=day):
                self.tools["bill_add"].function(name="Rent", amount="1", due_day=day)
        self.assertIn("day 31", self.say("bill_add", name="Rent", amount="1", due_day="31"))
        self.assertEqual(self.say("bill_due", "7"), "No saved bills fall due in the next 7 days.")
        with self.assertRaises(ValueError):
            self.tools["bill_due"].function("soon")

    def test_warranties(self):
        self.say("warranty_add", item="TV", expires="15 January 2027")
        self.say("warranty_add", item="Fridge", expires="1 November 2026")
        self.say("warranty_add", item="Laptop", expires="2028-05-01")
        self.assertEqual(self.say("warranty_expiring"), "Fridge expired on 01 November 2026; TV ends 15 January 2027.")
        self.assertEqual(self.say("warranty_expiring", "10"), "Fridge expired on 01 November 2026.")
        self.assertIn("Laptop ends 01 May 2028", self.say("warranty_expiring", "800"))
        self.assertEqual(self.say("warranty_find", "tv"), "1 found: TV, covered until 15 January 2027.")
        self.assertEqual(self.say("warranty_expiring", "0"), "Fridge expired on 01 November 2026.")
        self.clock.value = datetime(2025, 1, 1)
        self.assertEqual(self.say("warranty_expiring"), "No warranties end in the next 60 days.")

    def test_warranty_needs_a_real_date(self):
        for text in ("", "someday", "31 june 2027"):
            with self.assertRaises(ValueError, msg=text):
                self.tools["warranty_add"].function(item="TV", expires=text)


class LendTests(TrackerCase):
    def test_lend_and_return(self):
        self.say("lend_add", who="Sam", what="drill", direction="lent")
        self.say("lend_add", who="Zoe", what="ladder", direction="borrowed from")
        self.assertEqual(self.say("lend_find"), "2 found: ladder borrowed from Zoe; drill lent to Sam.")
        self.assertEqual(self.say("lend_return", "drill"), "Marked as returned: drill lent to Sam.")
        self.assertEqual(self.say("lend_find"), "1 found: ladder borrowed from Zoe.")  # returned ones drop off the list
        self.assertIn("found nothing", self.nothing("lend_return", "drill"))
        self.assertEqual(self.say("lend_return", "zoe ladder"), "Marked as returned: ladder borrowed from Zoe.")
        self.assertEqual(self.say("lend_find"), "You have no lend entries yet.")
        self.assertEqual(self.stored()["lend"][0]["returned"], "2026-12-21")

    def test_return_takes_the_newest_match_and_needs_words(self):
        self.say("lend_add", who="Sam", what="book", direction="lent")
        self.clock.advance(days=1)
        self.say("lend_add", who="Sam", what="book two", direction="lent")
        self.say("lend_return", "sam book")
        self.assertEqual(self.say("lend_find"), "1 found: book lent to Sam.")
        self.assertIn("found nothing", self.nothing("lend_return", ""))
        self.assertIn("found nothing", self.nothing("lend_return", "   "))
        self.assertIn("found nothing", self.nothing("lend_return", "unicorn"))


class HouseholdTests(TrackerCase):
    def test_plants(self):
        self.assertEqual(self.say("plant_status"), "I have no watering recorded for that.")
        self.assertEqual(self.say("plant_water", "Fern"), "Noted that you watered fern today.")
        self.say("plant_water", "Cactus")
        self.clock.advance(days=3)
        self.say("plant_water", "Fern")
        self.clock.advance(days=2, hours=5)
        self.assertEqual(self.say("plant_status"), "cactus was watered 5 days ago; fern was watered 2 days ago.")
        self.assertEqual(self.say("plant_status", "FER"), "fern was watered 2 days ago.")
        self.assertEqual(self.say("plant_status", "orchid"), "I have no watering recorded for that.")

    def test_a_plant_needs_a_name(self):
        for name in ("", "   "):
            with self.assertRaises(ValueError, msg=repr(name)):
                self.tools["plant_water"].function(name)
        self.assertFalse(self.ledger_file.exists())

    def test_medication_record(self):
        self.assertEqual(self.say("medication_today"), "You have logged no medication today.")
        self.assertEqual(
            self.say("medication_log", "ibuprofen", "200 mg"),
            "Logged ibuprofen 200 mg at 09:30 AM. This is a record, not advice.",
        )
        self.clock.advance(hours=6, minutes=15)
        self.say("medication_log", "vitamin D")
        self.assertEqual(self.say("medication_today"), "Today: ibuprofen 200 mg at 09:30 AM; vitamin D at 03:45 PM.")
        self.clock.advance(days=1)
        self.assertEqual(self.say("medication_today"), "You have logged no medication today.")

    def test_medication_needs_a_name(self):
        with self.assertRaises(ValueError):
            self.tools["medication_log"].function("")
        with self.assertRaises(ValueError):
            self.tools["medication_log"].function("  ", "5 mg")
        self.assertFalse(self.ledger_file.exists())

    def test_checklists(self):
        self.assertEqual(
            self.say("checklist_make", "Trip", "passport, tickets and charger"),
            "Made the trip checklist with 3 items. First: passport.",
        )
        self.assertEqual(self.say("checklist_next", "trip"), "Next on trip: passport. That is item 1 of 3.")
        self.assertEqual(self.say("checklist_check", "TRIP"), "Checked off passport. Next: tickets.")
        self.assertEqual(self.say("checklist_next", "trip"), "Next on trip: tickets. That is item 2 of 3.")
        self.assertEqual(self.say("checklist_check", "trip"), "Checked off tickets. Next: charger.")
        self.assertEqual(self.say("checklist_check", "trip"), "Checked off charger. That finishes the list.")
        self.assertEqual(self.say("checklist_check", "trip"), "The trip checklist is already finished.")
        self.assertEqual(self.say("checklist_next", "trip"), "The trip checklist is finished.")

    def test_unknown_checklists_and_remaking_one(self):
        self.assertIn("no checklist called gym", self.nothing("checklist_next", "gym"))
        self.assertIn("no checklist called gym", self.nothing("checklist_check", "gym"))
        self.say("checklist_make", "gym", "shoes; towel\nwater")
        self.say("checklist_check", "gym")
        self.say("checklist_make", "Gym", "bag")  # starts again, replacing the old one
        self.assertEqual(self.say("checklist_next", "gym"), "Next on gym: bag. That is item 1 of 1.")
        self.assertEqual(len(self.stored()["checklist"]), 1)

    def test_checklist_names_ignore_extra_spaces(self):
        self.say("checklist_make", "weekend   shop", "milk, eggs")
        self.assertIn("Next on weekend shop: milk", self.say("checklist_next", "  Weekend  Shop "))

    def test_checklist_needs_items_and_a_name(self):
        for items in ("", "  ", ", ;", "\n"):
            with self.assertRaises(ValueError, msg=repr(items)):
                self.tools["checklist_make"].function("trip", items)
        with self.assertRaises(ValueError):
            self.tools["checklist_make"].function("", "milk")


class RemoveTests(TrackerCase):
    def test_remove_takes_the_newest_match_and_asks_first(self):
        self.assertTrue(self.tools["remove_entry"].approval)
        self.assertEqual(TrackerSkills.ACTIONS, {"remove_entry"})
        for text in ("buy milk", "call mum", "buy bread"):
            self.say("note_add", text=text)
        self.assertEqual(self.say("remove_entry", "note", "buy"), "Removed the newest note entry matching that.")
        self.assertEqual(self.say("note_find"), "2 found: call mum; buy milk.")
        self.assertEqual(self.say("remove_entry", "note", "MILK"), "Removed the newest note entry matching that.")
        self.assertEqual(self.say("note_find"), "1 found: call mum.")

    def test_no_match_or_no_words_removes_nothing(self):
        self.say("note_add", text="buy milk")
        self.assertIn("found no note entry", self.nothing("remove_entry", "note", "bread"))
        self.assertIn("found no note entry", self.nothing("remove_entry", "note", ""))
        self.assertIn("found no note entry", self.nothing("remove_entry", "note", "!!!"))
        self.assertEqual(self.say("note_find"), "1 found: buy milk.")

    def test_list_names_may_be_plural_or_loosely_written(self):
        self.say("note_add", text="buy milk")
        self.say("warranty_add", item="TV", expires="1 June 2027")
        self.say("calorie_log", "300")
        self.say("plant_water", "fern")
        self.say("checklist_make", "trip", "a, b")
        self.assertIn("Removed the newest note", self.say("remove_entry", "Notes", "milk"))
        self.assertIn("Removed the newest warranty", self.say("remove_entry", "warranties", "tv"))
        self.assertIn("Removed the newest calorie", self.say("remove_entry", "calories", "300"))
        self.assertIn("Removed the newest plant", self.say("remove_entry", "plants", "fern"))
        self.assertIn("Removed the newest checklist", self.say("remove_entry", "checklists", "trip"))

    def test_unknown_lists_are_refused(self):
        for kind in ("", "bogus", "daily_ledger", "../etc", "__proto__", "\ud83d", "s", "ies"):
            self.assertIn("I can remove from", self.refused("remove_entry", kind, "x"), kind)

    def test_every_list_can_be_removed_from(self):
        samples = {
            "note": {"text": "alpha"},
            "contact": {"name": "alpha"},
            "birthday": {"name": "alpha", "date": "1 may"},
            "subscription": {"name": "alpha", "amount": "5"},
            "bill": {"name": "alpha", "amount": "5", "due_day": "3"},
            "warranty": {"item": "alpha", "expires": "1 may 2027"},
            "inventory": {"item": "alpha"},
            "bookmark": {"name": "alpha", "url": "https://a.com"},
            "gratitude": {"text": "alpha"},
            "car": {"text": "alpha"},
            "lend": {"who": "alpha", "what": "thing", "direction": "lent"},
        }
        for kind, fields in samples.items():
            self.say(f"{kind}_add", **fields)
            self.assertIn("Removed", self.say("remove_entry", kind, "alpha"), kind)
            self.assertIn("You have no", self.say(f"{kind}_find"), kind)
        for kind in NUMBERS:
            self.say(f"{kind}_log", "5")
            self.assertIn("Removed", self.say("remove_entry", kind, "5"), kind)


class PrivacyTests(TrackerCase):
    def assert_nothing_stored(self, secret):
        if self.ledger_file.exists():
            body = self.ledger_file.read_text(encoding="utf-8")
            for piece in (
                "hunter2",
                "4821",
                "4111",
                "123-45-6789",
                "abc123",
                "Aa1Bb2",
                "sk-abcdefgh",
                "Bearer",
                "apple pear",
            ):
                if piece in secret:
                    self.assertNotIn(piece, body, secret)

    def test_no_list_will_store_a_secret_in_any_field(self):
        for kind, (fields, _, _) in KINDS.items():
            filler = {
                "date": "1 may",
                "expires": "1 may 2027",
                "amount": "5",
                "due_day": "3",
                "period": "monthly",
                "direction": "lent",
            }
            for field in fields:
                for secret in SECRETS:
                    if field in ("phone", "email") and secret in LOOKS_ONLY_LIKE_A_KEY:
                        continue  # long mixed strings are normal in phone numbers and addresses
                    if field == "email" and re.fullmatch(r"(?:card )?[\d -]{16,}", secret):
                        continue  # an address has digits in it; only a phone field is checked for card numbers
                    args = {name: filler.get(name, "something") for name in fields}
                    args[field] = secret
                    with self.assertRaises(ValueError, msg=f"{kind}.{field}: {secret}"):
                        self.tools[f"{kind}_add"].function(**args)
                    self.assert_nothing_stored(secret)
        self.assertFalse(self.ledger_file.exists(), "nothing at all may have been written")

    def test_numbers_notes_plants_medication_and_checklists_refuse_secrets_too(self):
        for secret in SECRETS:
            for call in (
                lambda secret=secret: self.tools["water_log"].function("5", secret),
                lambda secret=secret: self.tools["mood_log"].function("5", secret),
                lambda secret=secret: self.tools["plant_water"].function(secret),
                lambda secret=secret: self.tools["medication_log"].function(secret),
                lambda secret=secret: self.tools["medication_log"].function("aspirin", secret),
                lambda secret=secret: self.tools["checklist_make"].function(secret, "a, b"),
                lambda secret=secret: self.tools["checklist_make"].function("list", f"milk, {secret}, eggs"),
            ):
                with self.assertRaises(ValueError, msg=secret):
                    call()
            self.assert_nothing_stored(secret)
        self.assertFalse(self.ledger_file.exists())

    def test_the_refusal_does_not_repeat_the_secret(self):
        with self.assertRaises(ValueError) as caught:
            self.tools["note_add"].function(text="my password is hunter2")
        self.assertNotIn("hunter2", str(caught.exception))
        self.assertIn("will not store", str(caught.exception))

    def test_a_refused_entry_leaves_earlier_ones_alone(self):
        self.say("note_add", text="buy milk")
        before = self.ledger_file.read_text(encoding="utf-8")
        with self.assertRaises(ValueError):
            self.tools["note_add"].function(text="pin 1234")
        self.assertEqual(self.ledger_file.read_text(encoding="utf-8"), before)


class PersistenceTests(TrackerCase):
    def test_everything_survives_a_restart(self):
        self.say("note_add", text="buy milk")
        self.say("water_log", "500")
        self.say("birthday_add", name="Ann", date="5 january")
        self.say("bill_add", name="Rent", amount="1200", due_day="25")
        self.say("checklist_make", "trip", "a, b")
        self.say("checklist_check", "trip")
        self.say("plant_water", "fern")
        self.say("lend_add", who="Sam", what="drill", direction="lent")
        self.say("lend_return", "drill")
        again = TrackerSkills(self.folder, now=self.clock).tools()
        self.assertEqual(again["note_find"].function("")["say"], "1 found: buy milk.")
        self.assertEqual(again["water_today"].function()["say"], "You have logged 500 ml of water today.")
        self.assertIn("Ann on 05 January", again["birthday_next"].function()["say"])
        self.assertIn("Rent 1,200.00 on 25 December", again["bill_due"].function()["say"])
        self.assertEqual(again["checklist_next"].function("trip")["say"], "Next on trip: b. That is item 2 of 2.")
        self.assertIn("fern was watered 0 days ago", again["plant_status"].function()["say"])
        self.assertEqual(again["lend_find"].function()["say"], "You have no lend entries yet.")

    def test_the_file_is_valid_json_with_no_temp_file_left(self):
        for n in range(20):
            self.say("note_add", text=f"note {n}")
        self.assertEqual(len(self.stored()["note"]), 20)
        self.assertEqual(sorted(p.name for p in self.folder.iterdir()), ["daily_ledger.json"])

    def test_a_missing_folder_is_created(self):
        nested = self.folder / "a" / "b"
        TrackerSkills(nested, now=self.clock).tools()["note_add"].function(text="hi")
        self.assertTrue((nested / "daily_ledger.json").exists())

    def test_damaged_files_are_set_aside_not_overwritten(self):
        notice = "Your saved lists were damaged, so I kept the old file as daily_ledger.corrupt-"
        for damage in (b"{not json", b"[1, 2]", b"null", b"\xff\xfe\x00bad", b"42", b'"x"', b'{"note": [1, 2'):
            folder = Path(tempfile.mkdtemp())
            (folder / "daily_ledger.json").write_bytes(damage)
            tools = TrackerSkills(folder, now=self.clock).tools()
            first = tools["note_find"].function("")["say"]
            self.assertTrue(first.startswith("You have no note entries yet."), damage)
            self.assertIn(notice, first, damage)  # said once, on the first answer
            self.assertEqual(tools["note_find"].function("")["say"], "You have no note entries yet.", damage)
            self.assertIn("no water logged", tools["water_today"].function()["say"], damage)
            self.assertEqual(tools["subscription_total"].function()["say"], "You have no subscriptions saved.")
            tools["note_add"].function(text="fresh start")
            self.assertEqual(tools["note_find"].function("")["say"], "1 found: fresh start.", damage)
            json.loads((folder / "daily_ledger.json").read_text(encoding="utf-8"))
            kept = sorted(folder.glob("daily_ledger.corrupt-*.json"))
            self.assertEqual(len(kept), 1, damage)
            self.assertEqual(kept[0].read_bytes(), damage)  # the old bytes are all still there

    def test_a_second_damage_keeps_both_old_files(self):
        for round_ in range(2):
            self.ledger_file.write_bytes(b"{broken %d" % round_)
            TrackerSkills(self.folder, now=self.clock).tools()["note_add"].function(text=f"n{round_}")
        kept = sorted(self.folder.glob("daily_ledger.corrupt-*.json"))
        self.assertEqual([p.read_bytes() for p in kept].sort(), [b"{broken 0", b"{broken 1"].sort())
        self.assertEqual(len(kept), 2)

    def test_an_empty_file_is_just_empty(self):
        self.ledger_file.write_bytes(b"")
        tools = TrackerSkills(self.folder, now=self.clock).tools()
        self.assertEqual(tools["note_find"].function("")["say"], "You have no note entries yet.")
        self.assertEqual(list(self.folder.glob("*corrupt*")), [])

    def test_a_file_that_cannot_be_read_right_now_is_not_replaced(self):
        self.say("note_add", text="keep me")
        before = self.ledger_file.read_text(encoding="utf-8")
        real = Path.read_text

        def locked(path, *args, **kwargs):
            if path.name == "daily_ledger.json":
                raise PermissionError("in use by another program")
            return real(path, *args, **kwargs)

        with (
            unittest.mock.patch.object(Path, "read_text", locked),
            unittest.mock.patch("time.sleep"),
            self.assertRaises(ValueError) as caught,
        ):
            self.tools["note_add"].function(text="this must not wipe the file")
        self.assertIn("changed nothing", str(caught.exception))
        self.assertEqual(self.ledger_file.read_text(encoding="utf-8"), before)

    def test_a_save_blocked_for_a_moment_is_retried(self):
        real = __import__("os").replace
        calls = []

        def flaky(source, target):
            calls.append(1)
            if len(calls) < 3:
                raise PermissionError("a backup program has the file")
            return real(source, target)

        with unittest.mock.patch("os.replace", flaky), unittest.mock.patch("time.sleep"):
            self.say("note_add", text="saved after retries")
        self.assertEqual(len(calls), 3)
        self.assertEqual(self.stored()["note"][0]["text"], "saved after retries")
        self.assertEqual(sorted(p.name for p in self.folder.iterdir()), ["daily_ledger.json"])

    def test_a_save_that_never_works_is_a_spoken_error_and_leaves_nothing_behind(self):
        self.say("note_add", text="first")
        before = self.ledger_file.read_text(encoding="utf-8")

        def always(source, target):
            raise PermissionError("locked")

        with (
            unittest.mock.patch("os.replace", always),
            unittest.mock.patch("time.sleep"),
            self.assertRaises(ValueError),
        ):
            self.tools["note_add"].function(text="second")
        self.assertEqual(self.ledger_file.read_text(encoding="utf-8"), before)
        self.assertEqual(sorted(p.name for p in self.folder.iterdir()), ["daily_ledger.json"])

    def test_hand_edited_rows_give_a_spoken_error_not_a_crash(self):
        self.ledger_file.write_text(
            json.dumps(
                {
                    "water": "abc",
                    "note": [1, 2, None],
                    "birthday": [{"name": "x"}],
                    "bill": [{"name": "b"}],
                    "warranty": [{"item": "a"}],
                    "subscription": [{"amount": "1", "period": "zzz"}],
                    "plant": [{"name": "fern"}],
                    "medication": [{"name": "m"}],
                    "checklist": [{"name": "t"}],
                    "lend": [{"who": "x"}],
                    "steps": [{"value": "x", "at": "yesterday"}],
                }
            ),
            encoding="utf-8",
        )
        for name, args in (
            ("water_today", ()),
            ("note_find", ("",)),
            ("birthday_next", ()),
            ("bill_due", ()),
            ("warranty_expiring", ()),
            ("subscription_total", ()),
            ("plant_status", ()),
            ("medication_today", ()),
            ("checklist_next", ("t",)),
            ("checklist_check", ("t",)),
            ("lend_find", ()),
            ("lend_return", ("x",)),
            ("steps_week", ()),
            ("remove_entry", ("note", "1")),
            ("lend_find", ("x",)),
        ):
            try:
                reply = self.tools[name].function(*args)
            except ValueError:
                continue
            except Exception as error:  # noqa: BLE001
                self.fail(f"{name} raised {type(error).__name__}: {error}")
            self.assertIsInstance(reply["say"], str)

    def test_concurrent_adds_from_eight_threads_lose_nothing(self):
        def work(index):
            for n in range(25):
                self.tools["note_add"].function(text=f"thread {index} note {n}")
                self.tools["water_log"].function("10")

        threads = [threading.Thread(target=work, args=(i,)) for i in range(8)]
        for thread in threads:
            thread.start()
        for thread in threads:
            thread.join(60)
        self.assertFalse(any(thread.is_alive() for thread in threads))
        data = self.stored()
        self.assertEqual(len(data["note"]), 200)
        self.assertEqual(
            {row["text"] for row in data["note"]}, {f"thread {i} note {n}" for i in range(8) for n in range(25)}
        )
        self.assertEqual(len(data["water"]), 200)
        self.assertEqual(sum(row["value"] for row in data["water"]), 2000)
        self.assertIn("2,000 ml", self.say("water_today"))
        self.assertEqual(sorted(p.name for p in self.folder.iterdir()), ["daily_ledger.json"])

    def test_two_instances_on_one_folder_do_not_overwrite_each_other(self):
        other = TrackerSkills(self.folder, now=self.clock).tools()

        def work(tools, tag):
            for n in range(30):
                tools["note_add"].function(text=f"{tag} {n}")

        threads = [threading.Thread(target=work, args=(tools, tag)) for tools, tag in ((self.tools, "a"), (other, "b"))]
        for thread in threads:
            thread.start()
        for thread in threads:
            thread.join(60)
        self.assertEqual(len(self.stored()["note"]), 60)

    def test_a_list_keeps_only_the_newest_five_thousand(self):
        rows = [{"at": "2026-01-01T00:00:00", "text": f"old {n}"} for n in range(MAX_PER_LIST)]
        self.ledger_file.write_text(json.dumps({"note": rows}), encoding="utf-8")
        self.say("note_add", text="brand new")
        kept = self.stored()["note"]
        self.assertEqual(len(kept), MAX_PER_LIST)
        self.assertEqual(kept[0]["text"], "old 1")  # the oldest fell off
        self.assertEqual(kept[-1]["text"], "brand new")

    def test_ledger_directly(self):
        ledger = Ledger(self.folder / "x.json")
        self.assertEqual(ledger.rows("a"), [])
        record = ledger.add("a", {"v": 1}, START)
        self.assertEqual(record, {"at": "2026-12-21T09:30:00", "v": 1})
        ledger.add("a", {"v": 2}, START)
        ledger.update("a", 0, {"v": 10})
        self.assertEqual([row["v"] for row in ledger.rows("a")], [10, 2])
        ledger.replace("a", [{"v": 3}])
        self.assertEqual(ledger.rows("a"), [{"v": 3}])
        self.assertEqual(ledger.rows("missing"), [])


class ReviewFixTests(TrackerCase):
    def test_leaks_are_refused_in_every_free_text_place(self):
        for text in MUST_BE_REFUSED:
            for call in (
                lambda text=text: self.tools["note_add"].function(text=text),
                lambda text=text: self.tools["gratitude_add"].function(text=text),
                lambda text=text: self.tools["car_add"].function(text="service", odometer=text),
                lambda text=text: self.tools["contact_add"].function(name="Bob", detail=text),
                lambda text=text: self.tools["inventory_add"].function(item=text),
                lambda text=text: self.tools["steps_log"].function("5", text),
            ):
                with self.assertRaises(ValueError, msg=text):
                    call()
        self.assertFalse(self.ledger_file.exists())

    def test_harmless_text_is_stored(self):
        for text in MUST_BE_STORED:
            self.assertIn("Saved", self.say("note_add", text=text), text)

    def test_phone_numbers_addresses_and_links_are_not_mistaken_for_secrets(self):
        for phone in ("+86 138 0013 8000", "0044 7911 123456", "+44 7911 123456", "(555) 123-4567"):
            self.assertIn("Saved", self.say("contact_add", name="Li", phone=phone), phone)
        self.assertIn("Saved", self.say("contact_add", name="John", email="John.Smith92@gmail.com"))
        self.assertIn(
            "Saved", self.say("bookmark_add", name="tweet", url="https://x.com/user/status/1234567890123456780")
        )
        with self.assertRaises(ValueError):
            self.tools["contact_add"].function(name="Eve", phone="4111 1111 1111 1111")  # that one is a card

    def test_matching_ignores_the_saved_time_and_filler_words(self):
        self.say("note_add", text="year 2026 goals")
        self.say("note_add", text="buy milk")  # saved on 2026-12-21 too, but says nothing of 2026
        self.assertEqual(self.say("note_find", "2026"), "1 found: year 2026 goals.")
        self.assertEqual(self.say("note_find", "12"), "I have no note entries matching that.")
        self.assertIn("Removed", self.say("remove_entry", "note", "2026"))
        self.assertEqual(self.say("note_find"), "1 found: buy milk.")  # the milk note was not touched
        self.assertIn("found no note entry", self.nothing("remove_entry", "note", "2026"))
        for text in ("the", "my the of", "09:30", "T09", "returned"):
            self.assertIn("found no note entry", self.nothing("remove_entry", "note", text), text)
        self.assertEqual(self.say("note_find"), "1 found: buy milk.")

    def test_lend_return_understands_a_sentence(self):
        self.say("lend_add", who="Sam", what="drill", direction="lent")
        self.say("lend_add", who="Zoe", what="ladder", direction="borrowed")
        self.assertEqual(self.say("lend_return", "sam returned the drill"), "Marked as returned: drill lent to Sam.")
        self.assertEqual(self.say("lend_find"), "1 found: ladder borrowed from Zoe.")
        self.assertIn("found nothing", self.nothing("lend_return", "returned"))
        self.assertIn("found nothing", self.nothing("lend_return", "2026"))
        self.assertEqual(self.say("lend_return", "I gave back the ladder to Zoe")[:19], "Marked as returned:")

    def test_removal_works_on_plural_and_loose_names_and_other_lists(self):
        for kind, add, match in (
            ("notes", ("note_add", {"text": "alpha"}), "alpha"),
            ("bills", ("bill_add", {"name": "alpha", "amount": "5", "due_day": "3"}), "alpha"),
            ("plants", ("plant_water", {"name": "alpha"}), "alpha"),
            ("Checklists", ("checklist_make", {"name": "alpha", "items": "a, b"}), "alpha"),
            ("medication", ("medication_log", {"name": "alpha"}), "alpha"),
            ("steps", ("steps_log", {"value": "1234"}), "1,234"),
        ):
            self.say(add[0], **add[1])
            self.assertIn("Removed", self.say("remove_entry", kind, match), kind)

    def test_removing_cannot_be_repeated_by_do_that_again(self):
        from jarvis.agent.loop import UNREPEATABLE_TOOLS

        self.assertIn("remove_entry", UNREPEATABLE_TOOLS)

    def test_numbers_have_sensible_limits(self):
        for name, ok, too_much in (
            ("water_log", "10000", "10001"),
            ("steps_log", "200000", "200001"),
            ("calorie_log", "20000", "20001"),
            ("exercise_log", "1440", "1441"),
            ("weight_log", "700", "701"),
            ("sleep_log", "24", "24.5"),
            ("mood_log", "10", "10.5"),
        ):
            self.tools[name].function(ok)
            with self.assertRaises(ValueError, msg=name):
                self.tools[name].function(too_much)

    def test_a_checklist_has_at_most_fifty_items(self):
        self.assertIn("with 50 items", self.say("checklist_make", "big", ", ".join(f"item {n}" for n in range(50))))
        with self.assertRaises(ValueError):
            self.tools["checklist_make"].function("bigger", ", ".join(f"item {n}" for n in range(51)))
        self.assertIn("with 1 item.", self.say("checklist_make", "tiny", "one"))

    def test_schema_asks_for_the_fields_the_phrases_always_give(self):
        self.assertEqual(self.tools["birthday_add"].required, ("name", "date"))
        self.assertEqual(self.tools["subscription_add"].required, ("name", "amount"))
        self.assertEqual(self.tools["bill_add"].required, ("name", "amount", "due_day"))
        self.assertEqual(self.tools["warranty_add"].required, ("item", "expires"))
        with self.assertRaises(ValueError):
            self.tools["bill_add"].validate({"name": "Rent"})
        for kind, field in (
            ("birthday", "date"),
            ("subscription", "amount"),
            ("bill", "amount"),
            ("warranty", "expires"),
        ):
            tool = self.tools[f"{kind}_add"]
            args = {"name": "x", "item": "x", "date": "1 may", "amount": "5", "due_day": "3", "expires": "1 may 2027"}
            args = {key: value for key, value in args.items() if key in tool.fields and key != field}
            with self.assertRaises(ValueError, msg=f"{kind} without {field}") as caught:
                tool.function(**args)
            self.assertIn(field, str(caught.exception))
        with self.assertRaises(ValueError) as caught:
            self.tools["lend_add"].function(who="Sam", what="", direction="lent")
        self.assertIn("what was lent", str(caught.exception))

    def test_descriptions_read_as_proper_english(self):
        for kind in KINDS:
            add, find = self.tools[f"{kind}_add"].description, self.tools[f"{kind}_find"].description
            for bad in ("entrys", "detailss", "borroweds", "notess"):
                self.assertNotIn(bad, find.replace("Find or list your saved ", ""), (kind, find))
            self.assertTrue(add.startswith("Save ") and add.endswith("."), add)
            self.assertTrue(find.startswith("Find or list your saved "), find)
        self.assertEqual(
            self.tools["note_find"].description, "Find or list your saved quick notes; an empty query shows the latest."
        )
        self.assertIn("things lent or borrowed", self.tools["lend_find"].description)
        self.assertIn("warranties", self.tools["warranty_find"].description)

    def test_an_inventory_line_without_a_place_has_no_dangling_in(self):
        self.assertEqual(
            self.say("inventory_add", item="plug in adapters", quantity="2"),
            "Saved something kept at home: 2 plug in adapters.",
        )
        self.assertEqual(self.say("inventory_find", "adapters"), "1 found: 2 plug in adapters.")
        self.assertEqual(
            self.say("inventory_add", item="keys", place="hall", quantity="1"),
            "Saved something kept at home: 1 keys in hall.",
        )

    def test_long_expired_warranties_drop_off_the_list(self):
        self.say("warranty_add", item="old", expires=(date(2026, 12, 21) - timedelta(days=91)).isoformat())
        self.say("warranty_add", item="recent", expires=(date(2026, 12, 21) - timedelta(days=90)).isoformat())
        said = self.say("warranty_expiring")
        self.assertIn("recent expired on", said)
        self.assertNotIn("old expired", said)
        self.assertEqual(self.say("warranty_find", "old")[:7], "1 found")  # still findable, just not announced

    def test_one_day_is_not_one_days(self):
        self.say("bill_add", name="Rent", amount="5", due_day="22")
        self.assertEqual(self.say("bill_due", "1"), "Due in the next 1 day: Rent 5.00 on 22 December.")
        self.assertEqual(self.say("bill_due", "0"), "No saved bills fall due in the next 0 days.")
        self.say("plant_water", "fern")
        self.clock.advance(days=1, hours=1)
        self.assertEqual(self.say("plant_status"), "fern was watered 1 day ago.")


class ToolTableTests(TrackerCase):
    def test_tool_names(self):
        expected = {f"{kind}_{suffix}" for kind in KINDS for suffix in ("add", "find")}
        expected |= {f"{kind}_log" for kind in NUMBERS} | set(SUMMARY_NAMES.values())
        expected |= {
            "birthday_next",
            "subscription_total",
            "bill_due",
            "warranty_expiring",
            "lend_return",
            "plant_water",
            "plant_status",
            "medication_log",
            "medication_today",
            "checklist_make",
            "checklist_next",
            "checklist_check",
            "remove_entry",
        }
        self.assertEqual(set(self.tools), expected)
        self.assertEqual(len(self.tools), 49)

    def test_fields_required_and_approval(self):
        for name, tool in self.tools.items():
            self.assertTrue(set(tool.required) <= set(tool.fields), name)
            self.assertTrue(all(kind == "string" for kind in tool.fields.values()), name)
            tool.validate({field: "x" for field in tool.required})
            self.assertEqual(bool(tool.approval), name == "remove_entry", name)
            self.assertTrue(tool.description.strip(), name)
        self.assertEqual(self.tools["lend_return"].required, ("match",))
        self.assertEqual(self.tools["checklist_make"].required, ("name", "items"))
        self.assertEqual(self.tools["remove_entry"].required, ("kind", "match"))
        self.assertEqual(self.tools["subscription_total"].fields, {})

    def test_every_tool_is_called_once(self):
        calls = [
            ("note_add", {"text": "alpha"}),
            ("note_find", {"query": "alpha"}),
            ("contact_add", {"name": "Bob", "phone": "1"}),
            ("contact_find", {}),
            ("birthday_add", {"name": "A", "date": "1 may"}),
            ("birthday_find", {"query": "a"}),
            ("subscription_add", {"name": "A", "amount": "1"}),
            ("subscription_find", {}),
            ("bill_add", {"name": "A", "amount": "1", "due_day": "1"}),
            ("bill_find", {}),
            ("warranty_add", {"item": "A", "expires": "1 may 2027"}),
            ("warranty_find", {}),
            ("inventory_add", {"item": "A"}),
            ("inventory_find", {}),
            ("bookmark_add", {"name": "A", "url": "https://a.com"}),
            ("bookmark_find", {}),
            ("gratitude_add", {"text": "a"}),
            ("gratitude_find", {}),
            ("car_add", {"text": "a"}),
            ("car_find", {}),
            ("lend_add", {"who": "A", "what": "b", "direction": "lent"}),
            ("lend_find", {}),
            *((f"{kind}_log", {"value": "5"}) for kind in NUMBERS),
            *((name, {}) for name in SUMMARY_NAMES.values()),
            ("birthday_next", {}),
            ("subscription_total", {}),
            ("bill_due", {}),
            ("warranty_expiring", {}),
            ("lend_return", {"match": "b"}),
            ("plant_water", {"name": "fern"}),
            ("plant_status", {}),
            ("medication_log", {"name": "m"}),
            ("medication_today", {}),
            ("checklist_make", {"name": "c", "items": "a, b"}),
            ("checklist_next", {"name": "c"}),
            ("checklist_check", {"name": "c"}),
            ("remove_entry", {"kind": "note", "match": "alpha"}),
        ]
        self.assertEqual({name for name, _ in calls}, set(self.tools))
        for name, args in calls:
            self.tools[name].validate(args)
            reply = self.tools[name].function(**args)
            self.assertTrue(reply["say"].strip(), name)
            self.assertTrue(reply["verified"], f"{name}: {reply['say']}")


class OddInputTests(TrackerCase):
    def test_every_tool_survives_odd_values(self):
        started = time.monotonic()
        for name, tool in self.tools.items():
            for value in ODD_VALUES:
                for fields in (tool.fields, tool.required):
                    kwargs = {field: value for field in fields}
                    try:
                        reply = run_with_timeout(lambda tool=tool, kwargs=kwargs: tool.function(**kwargs))
                    except ValueError:
                        continue
                    except AssertionError:
                        self.fail(f"{name} hung on {value[:20]!r}")
                    except Exception as error:  # noqa: BLE001
                        self.fail(f"{name}({value[:20]!r}) raised {type(error).__name__}: {error}")
                    self.assertIsInstance(reply["say"], str)
                    self.assertIsInstance(reply["verified"], bool)
        self.assertLess(time.monotonic() - started, 120)
        if self.ledger_file.exists():
            json.loads(self.ledger_file.read_text(encoding="utf-8"))  # whatever happened, the file is still valid

    def test_none_for_a_field(self):
        for name, tool in self.tools.items():
            if not tool.fields:
                continue
            try:
                tool.function(**{field: None for field in tool.fields})
            except ValueError:
                continue
            except Exception as error:  # noqa: BLE001
                self.fail(f"{name}(None) raised {type(error).__name__}: {error}")

    def test_extremely_long_text_is_capped(self):
        self.say("note_add", text="word " * 100_000)
        self.assertLessEqual(len(self.stored()["note"][0]["text"]), MAX_TEXT)
        self.assertLess(self.ledger_file.stat().st_size, 5000)


if __name__ == "__main__":
    unittest.main()
