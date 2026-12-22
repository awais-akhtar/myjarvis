"""The shared helpers of the everyday skill packs: numbers, dates, clock times, privacy check and replies."""

import unittest
from datetime import date, datetime

from jarvis.tools.daily_common import (
    WEEKDAYS,
    clock_text,
    fmt,
    looks_private,
    money,
    no,
    num,
    numbers,
    parse_clock,
    parse_date,
    plural,
    reply,
    shorten,
    units,
    whole,
)

TODAY = date(2026, 12, 21)  # a Monday


class NumTests(unittest.TestCase):
    def test_plain_and_decorated_numbers(self):
        for text, expected in (
            ("42", 42.0),
            ("  7  ", 7.0),
            ("-3.5", -3.5),
            (".5", 0.5),
            ("1,200.50", 1200.5),
            ("1,234,567", 1234567.0),
            ("$80", 80.0),
            ("15%", 15.0),
            ("about 12 apples", 12.0),
            ("0", 0.0),
        ):
            self.assertEqual(num(text), expected, text)

    def test_number_words(self):
        for text, expected in (("zero", 0), ("twenty", 20), ("Ninety", 90), ("half", 0.5), ("hundred", 100)):
            self.assertEqual(num(text), expected, text)

    def test_ints_and_floats_pass_through(self):
        self.assertEqual(num(5), 5.0)
        self.assertEqual(num(2.5), 2.5)

    def test_missing_number_names_what_was_missing(self):
        for text in ("", "   ", "abc", "None", "-", "$", None):
            with self.assertRaises(ValueError, msg=repr(text)) as caught:
                num(text, "the weight")
            self.assertIn("the weight", str(caught.exception))

    def test_a_number_too_long_to_hold_is_refused_not_infinite(self):
        with self.assertRaises(ValueError):
            num("9" * 400)
        with self.assertRaises(ValueError):
            numbers("1 and " + "9" * 400)
        self.assertEqual(num("9" * 300), float("9" * 300))  # large but representable stays a number

    def test_unicode_digits_and_surrogates_do_not_crash(self):
        self.assertEqual(num("\u0663"), 3.0)  # an Arabic-Indic three
        with self.assertRaises(ValueError):
            num("\ud83d")

    def test_comma_lists_are_not_glued_into_one_number(self):
        self.assertEqual(numbers("3,5,10"), [3, 5, 10])
        self.assertEqual(numbers("1,2,3"), [1, 2, 3])
        self.assertEqual(numbers("1,2345"), [1, 2345])
        self.assertEqual(num("1,2,3"), 1.0)


class NumbersTests(unittest.TestCase):
    def test_every_number_in_a_sentence(self):
        self.assertEqual(numbers("3, 5 and 10.5"), [3, 5, 10.5])
        self.assertEqual(numbers("1,200 and 2,345,678.9"), [1200, 2345678.9])
        self.assertEqual(numbers("temp -4 then 6"), [-4, 6])
        self.assertEqual(numbers(".25 plus 1"), [0.25, 1])

    def test_no_numbers_gives_an_empty_list(self):
        self.assertEqual(numbers(""), [])
        self.assertEqual(numbers("no digits here"), [])
        self.assertEqual(numbers("\ud83d"), [])


class FormatTests(unittest.TestCase):
    def test_fmt_trims_zeros_and_groups_thousands(self):
        for value, expected in (
            (12.0, "12"),
            (1234.5, "1,234.5"),
            (0.3333333, "0.33"),
            (0, "0"),
            (100, "100"),
            (10, "10"),
            (1_000_000, "1,000,000"),
            (-2.5, "-2.5"),
            (0.004, "0"),
            (0.005, "0.01"),
        ):
            self.assertEqual(fmt(value), expected, value)

    def test_fmt_never_shows_negative_zero(self):
        self.assertEqual(fmt(-0.001), "0")
        self.assertEqual(fmt(-0.0), "0")

    def test_fmt_places(self):
        self.assertEqual(fmt(1 / 3, 4), "0.3333")
        self.assertEqual(fmt(2.5, 0), "2")  # banker's rounding of round(), but no zeros are cut from "10"
        self.assertEqual(fmt(100, 0), "100")
        self.assertEqual(fmt(1234.5678, 1), "1,234.6")

    def test_money_always_has_two_places(self):
        self.assertEqual(money(5), "5.00")
        self.assertEqual(money(1234.5), "1,234.50")
        self.assertEqual(money(0.005 + 1), "1.00")
        self.assertEqual(money(-3), "-3.00")

    def test_plural(self):
        self.assertEqual(plural(1, "entry", "entries"), "1 entry")
        self.assertEqual(plural(2, "entry", "entries"), "2 entries")
        self.assertEqual(plural(0, "item"), "0 items")
        self.assertEqual(plural(1, "item"), "1 item")

    def test_replies(self):
        self.assertEqual(reply("hi"), {"say": "hi", "verified": True})
        self.assertEqual(no("nope"), {"say": "nope", "verified": False})
        self.assertEqual(reply("x", False), {"say": "x", "verified": False})


class WholeTests(unittest.TestCase):
    def test_default_and_range(self):
        self.assertEqual(whole("", 8, 1, 30), 8)
        self.assertEqual(whole(None, 8, 1, 30), 8)
        self.assertEqual(whole("5", 8, 1, 30), 5)
        self.assertEqual(whole("5.9", 8, 1, 30), 5)
        self.assertEqual(whole("500", 8, 1, 30), 30)
        self.assertEqual(whole("-4", 8, 1, 30), 1)

    def test_infinity_is_the_most_allowed_and_nonsense_is_a_value_error(self):
        self.assertEqual(whole("inf", 8, 1, 30), 30)
        self.assertEqual(whole("-inf", 8, 1, 30), 1)
        self.assertEqual(whole("1e999", 8, 1, 30), 30)
        for bad in ("nan", "abc", "1,5"):
            with self.assertRaises(ValueError, msg=bad):
                whole(bad, 8, 1, 30)


class ParseDateTests(unittest.TestCase):
    def test_formats(self):
        expected = date(1990, 3, 14)
        for text in (
            "1990-03-14",
            "1990-3-14",
            "14 March 1990",
            "14th march 1990",
            "14 Mar 1990",
            "march 14 1990",
            "March 14, 1990",
            "mar 14th, 1990",
            "14/03/1990",
            "14.03.1990",
            "  14   MARCH   1990  ",
        ):
            self.assertEqual(parse_date(text, TODAY), expected, text)

    def test_day_comes_first_in_slashed_dates(self):
        self.assertEqual(parse_date("03/04/2026", TODAY), date(2026, 4, 3))

    def test_relative_words(self):
        self.assertEqual(parse_date("today", TODAY), TODAY)
        self.assertEqual(parse_date("Now", TODAY), TODAY)
        self.assertEqual(parse_date("tomorrow", TODAY), date(2026, 12, 22))
        self.assertEqual(parse_date("yesterday", TODAY), date(2026, 12, 20))
        self.assertEqual(parse_date("tomorrow", date(2026, 12, 31)), date(2027, 1, 1))
        self.assertEqual(parse_date("yesterday", date(2024, 3, 1)), date(2024, 2, 29))

    def test_no_year_means_this_year(self):
        self.assertEqual(parse_date("5 may", TODAY), date(2026, 5, 5))
        self.assertEqual(parse_date("may 5", TODAY), date(2026, 5, 5))
        self.assertEqual(parse_date("29 february", date(2028, 1, 1)), date(2028, 2, 29))

    def test_default_today_is_the_real_today(self):
        self.assertEqual(parse_date("today"), date.today())

    def test_month_names_are_all_understood(self):
        month_names = "january february march april may june july august september october november december"
        for number, name in enumerate(month_names.split(), 1):
            self.assertEqual(parse_date(f"1 {name} 2026", TODAY), date(2026, number, 1))
            self.assertEqual(parse_date(f"1 {name[:3]} 2026", TODAY), date(2026, number, 1))

    def test_unreadable_dates_are_value_errors(self):
        for text in (
            "",
            "banana",
            "2026-02-30",
            "32/01/2026",
            "31 april 2026",
            "29 february 2026",
            "0 march 2026",
            "14 smarch 1990",
            "1990",
            "\ud83d",
            "0000-01-01",
            "10000-01-01",
        ):
            with self.assertRaises(ValueError, msg=text):
                parse_date(text, TODAY)

    def test_leap_day_exists_only_in_leap_years(self):
        self.assertEqual(parse_date("29 february 2000", TODAY), date(2000, 2, 29))
        self.assertEqual(parse_date("29 february 2024", TODAY), date(2024, 2, 29))
        for year in (1900, 2100, 2023):
            with self.assertRaises(ValueError, msg=str(year)):
                parse_date(f"29 february {year}", TODAY)

    def test_weekdays_list_is_monday_first(self):
        self.assertEqual(WEEKDAYS[TODAY.weekday()], "monday")
        self.assertEqual(len(WEEKDAYS), 7)


class ParseClockTests(unittest.TestCase):
    def test_times(self):
        for text, expected in (
            ("3:45 pm", (15, 45)),
            ("3:45pm", (15, 45)),
            ("15:30", (15, 30)),
            ("7 am", (7, 0)),
            ("7", (7, 0)),
            ("noon", (12, 0)),
            ("Midnight", (0, 0)),
            ("12 am", (0, 0)),
            ("12 pm", (12, 0)),
            ("12:30 am", (0, 30)),
            ("12:30 pm", (12, 30)),
            ("11:59 PM", (23, 59)),
            ("0:00", (0, 0)),
            ("23:59", (23, 59)),
            ("9 a.m.", (9, 0)),
        ):
            self.assertEqual(parse_clock(text), expected, text)

    def test_impossible_times_are_value_errors(self):
        for text in ("24:00", "9:60", "25", "", "abc", "3:5 pm", "-1:00", "\ud83d", "99:99 pm"):
            with self.assertRaises(ValueError, msg=text):
                parse_clock(text)

    def test_clock_text(self):
        for moment, expected in (
            (datetime(2026, 1, 1, 0, 5), "12:05 am"),
            (datetime(2026, 1, 1, 12, 0), "12:00 pm"),
            (datetime(2026, 1, 1, 13, 30), "1:30 pm"),
            (datetime(2026, 1, 1, 9, 7), "9:07 am"),
            (datetime(2026, 1, 1, 23, 59), "11:59 pm"),
        ):
            self.assertEqual(clock_text(moment), expected)

    def test_clock_text_round_trips_through_parse_clock(self):
        for hour in range(24):
            for minute in (0, 5, 59):
                text = clock_text(datetime(2026, 1, 1, hour, minute))
                self.assertEqual(parse_clock(text), (hour, minute), text)


class LooksPrivateTests(unittest.TestCase):
    def test_secrets_are_recognised(self):
        for text in (
            "my password is hunter2",
            "Passwords for the bank",
            "pass word reminder",
            "passcode 1234",
            "passphrase: correct horse",
            "PIN 4821",
            "my pin number is 4821",
            "pin code 9",
            "cvv 123",
            "CVC is on the back",
            "the OTP they sent",
            "a secret",
            "api key abc",
            "apikey abc",
            "private key",
            "security code",
            "recovery code: abc",
            "seed phrase",
            "social security number",
            "my SSN",
            "token for the site",
            "card 4111 1111 1111 1111",
            "4111-1111-1111-1111",
            "4111111111111111",
            "4222222222222",
            "4111.1111.1111.1111",
        ):
            self.assertTrue(looks_private(text), text)

    def test_ordinary_text_is_not_private(self):
        for text in (
            "",
            "buy milk and eggs",
            "call mum on Sunday",
            "passport renewal",
            "bypass the queue",
            "pinpoint the problem",
            "spinning class",
            "phone 0300 1234567",
            "order 123456",
            "tokenise the data",
            "meet at 14:30 on 12/03/2026",
            "ssnake",
        ):
            self.assertFalse(looks_private(text), text)

    def test_non_strings_do_not_crash(self):
        self.assertFalse(looks_private(None))
        self.assertFalse(looks_private(12345))
        self.assertTrue(looks_private(4111111111111111))
        self.assertFalse(looks_private("\ud83d"))


LEAKS_THAT_MUST_BE_CAUGHT = (
    "p@ssw0rd",
    "Pa55w0rd!",
    "login p@ssw0rd",
    "login hunter2",
    "my login is bob hunter2",
    "login: bob / hunter2",
    "wifi key is Xk29dkQ1",
    "Wi-Fi password Xk29dkQ1",
    "alarm code is 9981",
    "door code 1234#",
    "gate code 77",
    "4111.1111.1111.1111",
    "4111 1111 1111 1111",
    "123-45-6789",
    "account number 12345678",
    "routing 021000021",
    "passport number 123456789",
    "correct horse battery staple",
    "sort code 12-34-56",
    "pin 4821",
    "PIN code",
)
HARMLESS_TEXT = (
    "+86 138 0013 8000",
    "0044 7911 123456",
    "John.Smith92@gmail.com",
    "ISBN 9780141036144",
    "Buy a pin for the board",
    "Secret Santa on Friday",
    "fix the login bug",
    "login page redesign",
    "renew the passport",
    "https://twitter.com/user/status/1234567890123456780",
    "pin the poster on 5 May",
    "the account manager called",
    "order 9780141036144",
    "call 0300 123 4567",
)


class ReviewFixTests(unittest.TestCase):
    def test_passwords_logins_codes_and_cards_are_caught(self):
        for text in LEAKS_THAT_MUST_BE_CAUGHT:
            self.assertTrue(looks_private(text), text)

    def test_harmless_text_is_not_refused(self):
        for text in HARMLESS_TEXT:
            self.assertFalse(looks_private(text), text)

    def test_long_numbers_must_pass_the_card_check_digit(self):
        self.assertTrue(looks_private("4111111111111111"))  # a real test-card number
        self.assertFalse(looks_private("4111111111111112"))  # fails the check digit
        self.assertFalse(looks_private("0044791112345"))  # nobody's card starts with 0
        self.assertFalse(looks_private("4111111111111111", cards=False))
        self.assertTrue(looks_private("my password", cards=False))

    def test_minus_signs_are_not_dropped(self):
        for dash in ("\u2212", "\u2013", "\u2014", "-"):
            self.assertEqual(num(f"{dash}5"), -5.0)
        for text in ("1e5", "7:30", "2E+3", "12:00"):
            with self.assertRaises(ValueError, msg=text):
                num(text)
        self.assertEqual(num("5 eggs"), 5.0)
        self.assertEqual(num("5 e"), 5.0)

    def test_sept_is_a_month_and_odd_clock_hours_are_refused(self):
        self.assertEqual(parse_date("14 sept 2026", TODAY), date(2026, 9, 14))
        self.assertEqual(parse_date("sept 14 2026", TODAY), date(2026, 9, 14))
        for text in ("13 am", "0 pm", "13:30 pm", "0:30 am", "25 pm"):
            with self.assertRaises(ValueError, msg=text):
                parse_clock(text)
        self.assertEqual(parse_clock("0:30"), (0, 30))
        self.assertEqual(parse_clock("12 am"), (0, 0))

    def test_shorten_units_and_the_reply_cap(self):
        self.assertEqual(shorten("short", 10), "short")
        self.assertEqual(shorten("x" * 100, 10), "xxxxxxx...")
        self.assertLessEqual(len(shorten("word " * 100, 20)), 20)
        self.assertEqual(units(1, "hour"), "1 hour")
        self.assertEqual(units(2, "hour"), "2 hours")
        self.assertEqual(units(0, "day"), "0 days")
        self.assertEqual(units(1.5, "hour"), "1.5 hours")
        said = reply("y" * 5000)["say"]
        self.assertLessEqual(len(said), 320)
        self.assertTrue(said.endswith("..."))
        self.assertLessEqual(len(no("z" * 5000)["say"]), 320)
        self.assertEqual(reply("short")["say"], "short")


if __name__ == "__main__":
    unittest.main()
