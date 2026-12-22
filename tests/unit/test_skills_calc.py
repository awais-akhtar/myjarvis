"""Everyday sums: every figure is worked out here by a different route than the skill uses."""

import calendar
import contextlib
import re
import tempfile
import threading
import time
import unittest
from datetime import date, datetime, timedelta
from pathlib import Path

from jarvis.tools.skillpack import PACKS, build_skills
from jarvis.tools.skills_calc import CalcSkills
from jarvis.tools.timers import TimerBoard

TODAY = date(2026, 12, 21)  # a Monday
ODD_VALUES = (
    "",
    " ",
    "-1",
    "0",
    "-0",
    "0.0001",
    "1e999",
    "nan",
    "inf",
    "-inf",
    "9" * 400,
    "9" * 12,
    "\ud83d",
    "\U0001f600",
    "x" * 10000,
    "\u0663\u0664",
    "\uff11\uff12",
    "None",
    "$",
    "%",
    "1,2,3",
    "a b c",
    "12:99",
    "2026-13-45",
)


def run_with_timeout(function, seconds=10.0):
    """Runs a call on a thread so a hang fails the test instead of freezing the suite."""
    box = {}

    def work():
        try:
            box["value"] = function()
        except BaseException as error:  # noqa: BLE001 - the caller decides what is acceptable
            box["error"] = error

    thread = threading.Thread(target=work, daemon=True)
    thread.start()
    thread.join(seconds)
    if thread.is_alive():
        raise AssertionError("call did not finish in time")
    if "error" in box:
        raise box["error"]
    return box["value"]


class CalcCase(unittest.TestCase):
    def setUp(self):
        self.skills = CalcSkills(today=lambda: TODAY, now=lambda: datetime(2026, 12, 21, 12, 0))
        self.tools = self.skills.tools()

    def say(self, name, *args, **kwargs):
        reply = self.tools[name].function(*args, **kwargs)
        self.assertIsInstance(reply["say"], str)
        self.assertIsInstance(reply["verified"], bool)
        return reply["say"]

    def refused(self, name, *args, **kwargs):
        reply = self.tools[name].function(*args, **kwargs)
        self.assertFalse(reply["verified"], reply["say"])
        return reply["say"]


class MoneyTests(CalcCase):
    def test_percent_of(self):
        self.assertEqual(self.say("percent_of", "15%", "200"), "15 percent of 200 is 30.")
        self.assertEqual(self.say("percent_of", "12.5", "$1,200"), "12.5 percent of 1,200 is 150.")
        self.assertEqual(self.say("percent_of", "0", "50"), "0 percent of 50 is 0.")
        self.assertEqual(self.say("percent_of", "-10", "50"), "-10 percent of 50 is -5.")

    def test_percent_change(self):
        self.assertIn("an increase of 25 percent", self.say("percent_change", "80", "100"))
        self.assertIn("a decrease of 20 percent", self.say("percent_change", "100", "80"))
        self.assertIn("an increase of 0 percent", self.say("percent_change", "5", "5"))
        self.assertIn("an increase of 50 percent", self.say("percent_change", "-50", "-25"))
        self.assertIn("a decrease of 100 percent", self.say("percent_change", "10", "0"))
        self.assertIn("zero", self.refused("percent_change", "0", "10"))

    def test_add_percent(self):
        self.assertEqual(self.say("add_percent", "100", "20"), "100 plus 20 percent is 120.00, which adds 20.00.")
        self.assertIn("1,075.00", self.say("add_percent", "1,000", "7.5"))

    def test_discount_price(self):
        self.assertEqual(self.say("discount_price", "80", "25"), "80 with 25 percent off is 60.00. You save 20.00.")
        self.assertIn("is 0.00", self.say("discount_price", "80", "100"))
        self.assertIn("between 0 and 100", self.refused("discount_price", "80", "150"))
        self.assertIn("between 0 and 100", self.refused("discount_price", "80", "-5"))

    def test_tip(self):
        self.assertEqual(
            self.say("tip_amount", "50", "18"), "A 18 percent tip on 50.00 is 9.00, so the total is 59.00."
        )
        self.assertIn("is 6.00, so the total is 46.00", self.say("tip_amount", "40"))
        self.assertIn("is 6.00, so the total is 46.00", self.say("tip_amount", "40", ""))
        with self.assertRaises(ValueError):
            self.tools["tip_amount"].function("0")
        with self.assertRaises(ValueError):
            self.tools["tip_amount"].function("-20", "10")

    def test_loan_payment_matches_an_amortisation_schedule(self):
        # 200,000 at 6 percent for 30 years is the textbook 1,199.10 a month.
        said = self.say("loan_payment", "200000", "6", "30")
        self.assertIn("costs 1,199.10 a month", said)
        payment = float(re.search(r"costs ([\d,.]+) a month", said)[1].replace(",", ""))
        balance = 200000.0
        for _ in range(360):  # pay it off month by month; the rounded payment leaves only pennies over
            balance = balance * (1 + 0.06 / 12) - payment
        self.assertLess(abs(balance), 5)
        exact = 200000 * (0.005 * 1.005**360) / (1.005**360 - 1)  # a second, algebraically different form
        self.assertAlmostEqual(payment, exact, delta=0.005)
        self.assertIn(f"{exact * 360:,.2f} in total", said)

    def test_loan_with_no_interest_and_short_terms(self):
        self.assertEqual(
            self.say("loan_payment", "1200", "0", "1"),
            "Borrowing 1,200.00 at 0 percent over 1 year costs 100.00 a month, 1,200.00 in total, "
            "of which 0.00 is interest.",
        )
        self.assertIn("costs 1,004.17 a month", self.say("loan_payment", "1000", "5", "0.001"))  # under one month
        self.assertIn("a month", self.say("loan_payment", "1000", "8", "0.5"))

    def test_loan_bad_input_is_a_value_error(self):
        for args in (("0", "5", "5"), ("-1000", "5", "5"), ("1000", "5", "0"), ("1000", "5", "-2"), ("", "5", "5")):
            with self.assertRaises(ValueError, msg=str(args)):
                self.tools["loan_payment"].function(*args)

    def test_loan_that_cannot_work_out_is_a_value_error_not_a_zero_division(self):
        with self.assertRaises(ValueError):
            self.tools["loan_payment"].function("1000", "-1200", "5")  # a monthly rate of minus 100 percent
        self.assertIn("a month", self.say("loan_payment", "1000", "1000000", "100"))

    def test_compound_interest(self):
        monthly = 1000.0
        for _ in range(120):
            monthly *= 1 + 0.05 / 12
        self.assertIn(f"grows to {monthly:,.2f}", self.say("compound_interest", "1000", "5", "10", "12"))
        self.assertIn("grows to 1,647.01", self.say("compound_interest", "1000", "5", "10"))
        yearly = 1000 * 1.05**10
        self.assertIn(f"grows to {yearly:,.2f}", self.say("compound_interest", "1000", "5", "10", "1"))
        self.assertIn("compounded 1 time a year", self.say("compound_interest", "1000", "5", "10", "0"))
        self.assertIn("grows to 1,000.00", self.say("compound_interest", "1000", "0", "10"))

    def test_compound_interest_that_overflows_is_a_value_error(self):
        with self.assertRaises(ValueError):
            self.tools["compound_interest"].function("1000", "10", "1000000000")
        with self.assertRaises(ValueError):
            self.tools["compound_interest"].function("1000", "10", "1" + "0" * 12, "1")

    def test_simple_interest(self):
        self.assertEqual(
            self.say("simple_interest", "1000", "5", "3"),
            "Simple interest on 1,000.00 at 5 percent for 3 years is 150.00, giving 1,150.00.",
        )

    def test_savings_goal(self):
        self.assertIn("put aside 100.00 a month", self.say("savings_goal", "1200", "12"))
        self.assertIn("put aside 83.33 a month", self.say("savings_goal", "1200", "12", "200"))
        self.assertIn("already reached", self.say("savings_goal", "1000", "6", "1000"))
        self.assertIn("already reached", self.say("savings_goal", "1000", "6", "5000"))
        for months in ("0", "-3"):
            with self.assertRaises(ValueError):
                self.tools["savings_goal"].function("1000", months)

    def test_pay_conversions(self):
        said = self.say("hourly_to_salary", "25")
        self.assertIn("52,000.00 a year, 4,333.33 a month", said)
        self.assertIn("a year", self.say("hourly_to_salary", "20", "30"))
        self.assertIn("31,200.00 a year", self.say("hourly_to_salary", "20", "30"))
        self.assertIn("is 25.00 an hour", self.say("salary_to_hourly", "52000"))
        self.assertIn("is 50.00 an hour", self.say("salary_to_hourly", "52000", "20"))
        with self.assertRaises(ValueError):
            self.tools["salary_to_hourly"].function("52000", "0")

    def test_fuel_cost(self):
        self.assertEqual(
            self.say("fuel_cost", "300", "8", "1.5"),
            "300 km at 8 litres per 100 km uses 24 litres and costs 36.00.",
        )

    def test_grade_needed(self):
        self.assertIn("you need 70.", self.say("grade_needed", "90", "25", "85"))  # (85 - 67.5) / 0.25
        self.assertIn("more than 100", self.say("grade_needed", "80", "20", "85"))  # (85 - 64) / 0.2 = 105
        self.assertIn("you need 85.", self.say("grade_needed", "50", "100", "85"))
        for weight in ("0", "-5", "120"):
            self.assertIn("between 1 and 100", self.refused("grade_needed", "80", weight, "90"))


class ListOfNumbersTests(CalcCase):
    def test_sum_average_median_min_max(self):
        self.assertEqual(self.say("sum_numbers", "3, 5 and 10.5"), "The sum of 3 numbers is 18.5.")
        self.assertEqual(self.say("sum_numbers", "1,2,3"), "The sum of 3 numbers is 6.")
        self.assertEqual(self.say("sum_numbers", "1,200 and 800"), "The sum of 2 numbers is 2,000.")
        self.assertEqual(self.say("average_numbers", "3, 5 and 10.5"), "The average of 3 numbers is 6.1667.")
        self.assertEqual(self.say("median_numbers", "5 1 3"), "The median is 3.")
        self.assertEqual(self.say("median_numbers", "4 1 2 3"), "The median is 2.5.")
        self.assertEqual(self.say("median_numbers", "7"), "The median is 7.")
        self.assertEqual(self.say("min_max_numbers", "4, -2, 9 and 0.5"), "The smallest is -2 and the largest is 9.")

    def test_no_numbers_is_a_value_error(self):
        for name in ("sum_numbers", "average_numbers", "median_numbers", "min_max_numbers"):
            for text in ("", "no digits", "\ud83d"):
                with self.assertRaises(ValueError, msg=f"{name} {text!r}"):
                    self.tools[name].function(text)

    def test_a_huge_list_is_quick(self):
        text = " ".join(str(n) for n in range(1, 50001))
        said = run_with_timeout(lambda: self.say("sum_numbers", text))
        self.assertIn(f"{sum(range(1, 50001)):,}", said)


class NumberFactTests(CalcCase):
    def test_gcd_lcm(self):
        self.assertIn("divisor is 6 and the least common multiple is 36", self.say("gcd_lcm", "12", "18"))
        self.assertIn("divisor is 1 and the least common multiple is 85", self.say("gcd_lcm", "17", "5"))
        self.assertIn("divisor is 6 and the least common multiple is 36", self.say("gcd_lcm", "-12", "18"))
        self.assertIn("divisor is 7 and the least common multiple is 7", self.say("gcd_lcm", "7", "7"))
        self.assertIn("more than zero", self.refused("gcd_lcm", "0", "5"))

    def test_primes_against_a_sieve(self):
        sieve = [True] * 2000
        sieve[0] = sieve[1] = False
        for i in range(2, 45):
            if sieve[i]:
                for j in range(i * i, 2000, i):
                    sieve[j] = False
        for n in range(-3, 2000):
            said = self.say("prime_check", str(n))
            self.assertEqual("is a prime number" in said, n >= 0 and sieve[n], f"{n}: {said}")

    def test_prime_edges(self):
        self.assertIn("91 is not prime; it divides by 7", self.say("prime_check", "91"))
        self.assertIn("is a prime number", self.say("prime_check", "999999999989"))  # the largest prime below 10^12
        self.assertIn("divides by 2", run_with_timeout(lambda: self.say("prime_check", str(10**12))))
        self.assertIn("too large", self.refused("prime_check", str(10**12 + 1)))
        self.assertIn("not a prime", self.say("prime_check", "0"))
        self.assertIn("not a prime", self.say("prime_check", "-7"))

    def test_factorial(self):
        self.assertEqual(self.say("factorial", "0"), "0 factorial is 1.")
        self.assertEqual(self.say("factorial", "5"), "5 factorial is 120.")
        self.assertEqual(self.say("factorial", "20"), "20 factorial is 2432902008176640000.")
        self.assertEqual(
            self.say("factorial", "21"), "21 factorial has 20 digits and begins 510909421717."
        )  # 51,090,942,171,709,440,000
        self.assertIn("has 307 digits", self.say("factorial", "170"))
        self.assertIn("from 0 to 170", self.refused("factorial", "171"))
        self.assertIn("from 0 to 170", self.refused("factorial", "-1"))

    def test_number_to_words(self):
        for number, words in (
            ("0", "zero."),
            ("13", "thirteen."),
            ("20", "twenty."),
            ("21", "twenty-one."),
            ("99", "ninety-nine."),
            ("100", "one hundred."),
            ("101", "one hundred one."),
            ("110", "one hundred ten."),
            ("1001", "one thousand one."),
            ("1,000", "one thousand."),
            ("12345", "twelve thousand three hundred forty-five."),
            ("999999", "nine hundred ninety-nine thousand nine hundred ninety-nine."),
            ("1000000", "one million."),
            ("1234567", "one million two hundred thirty-four thousand five hundred sixty-seven."),
            ("1000000000", "one billion."),
            ("-5", "minus five."),
            ("-1001", "minus one thousand one."),
            (
                "999999999999",
                "nine hundred ninety-nine billion nine hundred ninety-nine million "
                "nine hundred ninety-nine thousand nine hundred ninety-nine.",
            ),
        ):
            self.assertEqual(self.say("number_to_words", number), words, number)
        self.assertIn("too large", self.refused("number_to_words", "1000000000000"))
        self.assertEqual(self.say("number_to_words", "twenty"), "twenty.")

    @staticmethod
    def roman_of(n):
        out = ""
        for size, letters in (
            (1000, "M"),
            (900, "CM"),
            (500, "D"),
            (400, "CD"),
            (100, "C"),
            (90, "XC"),
            (50, "L"),
            (40, "XL"),
            (10, "X"),
            (9, "IX"),
            (5, "V"),
            (4, "IV"),
            (1, "I"),
        ):
            out += letters * (n // size)
            n %= size
        return out

    def test_roman_numerals_round_trip_for_every_number(self):
        function = self.tools["roman_numeral"].function
        for n in range(1, 4000):
            numeral = self.roman_of(n)
            self.assertEqual(function(str(n))["say"], f"{n} is {numeral} in Roman numerals.")
            self.assertEqual(function(numeral)["say"], f"{numeral} is {n}.")

    def test_roman_known_values_and_limits(self):
        for n, numeral in (
            (4, "IV"),
            (9, "IX"),
            (40, "XL"),
            (90, "XC"),
            (400, "CD"),
            (900, "CM"),
            (1994, "MCMXCIV"),
            (2024, "MMXXIV"),
            (3999, "MMMCMXCIX"),
        ):
            self.assertEqual(self.say("roman_numeral", str(n)), f"{n} is {numeral} in Roman numerals.")
        self.assertEqual(self.say("roman_numeral", "mcmxciv"), "MCMXCIV is 1994.")
        for out_of_range in ("0", "4000", "-5"):
            self.assertIn("1 to 3999", self.refused("roman_numeral", out_of_range))
        with self.assertRaises(ValueError):
            self.tools["roman_numeral"].function("")
        with self.assertRaises(ValueError):
            self.tools["roman_numeral"].function("hello")

    def test_base_convert_known_values(self):
        for args, expected in (
            (("255", "10", "16"), "ff"),
            (("255", "10", "2"), "11111111"),
            (("ff", "16", "2"), "11111111"),
            (("FF", "16", "10"), "255"),
            (("-10", "10", "2"), "-1010"),
            (("0", "10", "2"), "0"),
            (("1111 0000", "2", "16"), "f0"),
            (("zz", "36", "10"), "1295"),
            (("777", "8", "10"), "511"),
            (("10",), "1010"),
        ):
            self.assertIn(f" is {expected} in base ", self.say("base_convert", *args), args)

    def test_base_convert_round_trips_in_every_base(self):
        function = self.tools["base_convert"].function
        for value in (0, 1, 7, 35, 36, 255, 1295, 65535, 10**9 + 7, 2**64 + 1, -12345):
            for base in range(2, 37):
                converted = re.search(r"is (\S+) in base", function(str(value), "10", str(base))["say"])[1]
                self.assertEqual(int(converted, base), value, f"{value} in base {base}")
                again = re.search(r"is (\S+) in base", function(converted, str(base), "10")["say"])[1]
                self.assertEqual(int(again), value)

    def test_base_convert_bad_input(self):
        for base in ("1", "37", "0", "-2"):
            self.assertIn("2 to 36", self.refused("base_convert", "10", base, "2"))
            self.assertIn("2 to 36", self.refused("base_convert", "10", "10", base))
        for bad in ("2", "xyz", "", "\ud83d", "1.5", "9" * 5000):
            with self.assertRaises(ValueError, msg=bad[:20]):
                self.tools["base_convert"].function(bad, "2", "10")

    def test_colours(self):
        self.assertIn(
            "hex #ff0000, RGB 255, 0, 0, hue 0 degrees, saturation 100 percent, brightness 100",
            self.say("color_convert", "red"),
        )
        self.assertIn("hex #ff8800, RGB 255, 136, 0, hue 32 degrees", self.say("color_convert", "#ff8800"))
        self.assertIn("hex #ff8800", self.say("color_convert", "FF8800"))
        self.assertIn("hex #ffffff", self.say("color_convert", "255 255 255"))
        self.assertIn(
            "hex #000000, RGB 0, 0, 0, hue 0 degrees, saturation 0 percent, brightness 0",
            self.say("color_convert", "black"),
        )
        self.assertIn(
            "hex #808080, RGB 128, 128, 128, hue 0 degrees, saturation 0 percent, brightness 50",
            self.say("color_convert", "grey"),
        )
        self.assertIn("hue 240", self.say("color_convert", "blue"))
        self.assertIn("hex #0a141e", self.say("color_convert", "10, 20, 30"))
        for bad in ("", "xyz", "300 2 3", "1 2", "1 2 3 4", "gggggg", "-1 0 0", "\ud83d"):
            self.assertIn("Give a colour", self.refused("color_convert", bad), bad)

    def test_paper_sizes(self):
        self.assertEqual(self.say("paper_size", "a4"), "A4 is 210 by 297 millimetres, 8.3 by 11.7 inches.")
        self.assertEqual(self.say("paper_size", "A4 paper"), "A4 is 210 by 297 millimetres, 8.3 by 11.7 inches.")
        self.assertEqual(self.say("paper_size", "letter"), "Letter is 216 by 279 millimetres, 8.5 by 11.0 inches.")
        self.assertIn("841 by 1189", self.say("paper_size", "a0"))
        self.assertIn("I know A0 to A6", self.refused("paper_size", "a7"))
        self.assertIn("I know A0 to A6", self.refused("paper_size", ""))


class HealthTests(CalcCase):
    def test_bmi(self):
        for weight, height, band in (
            ("70", "175", "in the healthy range"),  # 22.9
            ("50", "180", "underweight"),  # 15.4
            ("85", "175", "overweight"),  # 27.8
            ("100", "170", "in the obese range"),  # 34.6
            ("18.5", "100", "in the healthy range"),  # exactly on the lower edge
            ("18.4", "100", "underweight"),
            ("25", "100", "overweight"),  # exactly on the next edge
            ("30", "100", "in the obese range"),
        ):
            value = float(weight) / (float(height) / 100) ** 2
            self.assertIn(f"Your BMI is {value:.1f}, which is {band}.", self.say("bmi", weight, height), weight)
        for args in (("0", "170"), ("70", "0"), ("-70", "170"), ("70", ""), ("abc", "170")):
            with self.assertRaises(ValueError, msg=str(args)):
                self.tools["bmi"].function(*args)

    def test_bmr_uses_mifflin_st_jeor(self):
        # man 75 kg, 180 cm, 30: 750 + 1125 - 150 + 5 = 1730; woman 60 kg, 165 cm, 25: 600 + 1031.25 - 125 - 161
        self.assertIn(
            "about 1730 calories a day; with light activity about 2379", self.say("bmr", "75", "180", "30", "male")
        )
        self.assertIn(
            "about 1345 calories a day; with light activity about 1850",
            self.say("bmr", "60", "165", "25", "female"),
        )
        self.assertIn("about 1345 calories", self.say("bmr", "60", "165", "25"))
        self.assertIn("about 1730 calories", self.say("bmr", "75", "180", "30", "M"))
        self.assertIn("about 1345 calories", self.say("bmr", "60", "165", "25", "anything else"))
        for age in ("0", "-5", "", "old"):
            with self.assertRaises(ValueError, msg=age):
                self.tools["bmr"].function("70", "170", age)

    def test_heart_rate_zones(self):
        self.assertEqual(
            self.say("heart_rate_zones", "30"),
            "Estimated maximum heart rate 190. warm-up 95 to 114; fat burn 114 to 133; cardio 133 to 152; "
            "hard 152 to 171; maximum 171 to 190.",
        )
        for age in ("0", "-5", "", "x"):
            with self.assertRaises(ValueError, msg=age):
                self.tools["heart_rate_zones"].function(age)

    def test_pace(self):
        self.assertEqual(
            self.say("pace_calculator", "10", "50"), "10 km in 50 minutes is a pace of 5:00 per km, 12 km an hour."
        )
        self.assertIn("pace of 5:30 per km", self.say("pace_calculator", "5", "27.5"))
        self.assertIn("pace of 6:00 per km", self.say("pace_calculator", "1", "5.999"))  # not 5:60
        self.assertIn("pace of 4:59 per km", self.say("pace_calculator", "1", "4.99"))
        for minutes in ("5.9999", "5.99", "7.9916", "12.999"):
            seconds = int(re.search(r":(\d\d) per km", self.say("pace_calculator", "1", minutes))[1])
            self.assertLess(seconds, 60, minutes)
        for args in (("0", "20"), ("5", "0"), ("-5", "20")):
            with self.assertRaises(ValueError, msg=str(args)):
                self.tools["pace_calculator"].function(*args)

    def test_wind_chill(self):
        v = 20**0.16
        chill = 13.12 + 0.6215 * -10 - 11.37 * v + 0.3965 * -10 * v
        self.assertEqual(self.say("wind_chill", "-10", "20"), f"It will feel like {chill:.0f} degrees Celsius.")
        self.assertIn("It will feel like -18 degrees", self.say("wind_chill", "-10", "20"))
        for t, w in (("15", "20"), ("-5", "3"), ("11", "40")):
            self.assertIn("only applies at 10 degrees or colder", self.say("wind_chill", t, w))


class CookingTests(CalcCase):
    def test_recipe_scale(self):
        self.assertEqual(self.say("recipe_scale", "2", "4", "6"), "2 for 4 servings becomes 3 for 6 servings.")
        self.assertEqual(self.say("recipe_scale", "1.5", "2", "1"), "1.5 for 2 servings becomes 0.75 for 1 serving.")
        with self.assertRaises(ValueError):
            self.tools["recipe_scale"].function("2", "0", "6")

    def test_cooking_conversions(self):
        for args, expected in (
            (("1", "cup", "ml"), "1 cup is 236.588 ml."),
            (("1", "cups", "tbsp"), "1 cups is 16 tbsp."),
            (("2", "tbsp", "tsp"), "2 tbsp is 6 tsp."),
            (("1", "gallon", "quarts"), "1 gallon is 4 quarts."),
            (("1", "quart", "pints"), "1 quart is 2 pints."),
            (("1", "lb", "oz"), "1 lb is 16 oz."),
            (("1", "kg", "pounds"), "1 kg is 2.205 pounds."),
            (("500", "g", "kg"), "500 g is 0.5 kg."),
            (("1", "l", "ml"), "1 l is 1,000 ml."),
            (("8", "fl oz", "cup"), "8 fl oz is 1 cup."),
            (("1", "fluid ounce", "tbsp"), "1 fluid ounce is 2 tbsp."),
            (("0", "cup", "ml"), "0 cup is 0 ml."),
        ):
            self.assertEqual(self.say("cooking_convert", *args), expected, args)

    def test_cooking_refusals(self):
        self.assertIn("mixes volume and weight", self.refused("cooking_convert", "1", "cup", "grams"))
        self.assertIn("mixes volume and weight", self.refused("cooking_convert", "1", "kg", "litres"))
        for pair in (("furlongs", "cups"), ("", ""), ("cups", "fortnights")):
            self.assertIn("I know teaspoons", self.refused("cooking_convert", "1", *pair))


class DateTests(CalcCase):
    def test_add_time(self):
        self.assertEqual(self.say("add_time", "11 pm", "2", "30"), "That is 1:30 am the next day.")
        self.assertEqual(self.say("add_time", "9:15 am", "0", "45"), "That is 10:00 am.")
        self.assertEqual(self.say("add_time", "noon"), "That is 12:00 pm.")
        self.assertEqual(self.say("add_time", "12 am", "-1"), "That is 11:00 pm the day before.")
        self.assertEqual(self.say("add_time", "8 am", "50"), "That is 10:00 am 2 days later.")
        self.assertEqual(self.say("add_time", "23:30", "0.5"), "That is 12:00 am the next day.")
        with self.assertRaises(ValueError):
            self.tools["add_time"].function("25:00", "1")
        with self.assertRaises(ValueError):
            self.tools["add_time"].function("11 pm", "1" + "0" * 12)  # adds past the year 9999

    def test_time_difference(self):
        self.assertEqual(
            self.say("time_difference", "9 am", "5:30 pm"), "From 9 am to 5:30 pm is 8 hours and 30 minutes."
        )
        self.assertIn("is 4 hours and 0 minutes", self.say("time_difference", "10 pm", "2 am"))
        self.assertIn("is 0 hours and 0 minutes", self.say("time_difference", "6:15", "6:15"))
        self.assertIn("is 23 hours and 59 minutes", self.say("time_difference", "00:01", "00:00"))
        with self.assertRaises(ValueError):
            self.tools["time_difference"].function("9 am", "later")

    def test_age_from_birthdate(self):
        born = date(1990, 6, 15)
        years = 36
        said = self.say("age_from_birthdate", "15 june 1990")
        self.assertIn(f"you are {years} years old, {(TODAY - born).days:,} days", said)
        self.assertIn(f"next birthday is in {(date(2027, 6, 15) - TODAY).days} days", said)
        self.assertIn("Born 15 June 1990", said)

    def test_age_on_the_birthday_itself_and_the_day_before(self):
        today = self.say("age_from_birthdate", "21 december 1990")
        self.assertIn("you are 36 years old", today)
        self.assertIn("Today is the birthday.", today)
        self.assertNotIn("next birthday", today)
        self.assertIn("you are 35 years old", self.say("age_from_birthdate", "22 december 1990"))
        self.assertIn("next birthday is in 1 day.", self.say("age_from_birthdate", "22 december 1990"))
        self.assertIn("you are 0 years old, 0 days", self.say("age_from_birthdate", "today"))
        self.assertIn("in the future", self.refused("age_from_birthdate", "22 december 2026"))

    def test_next_birthday_is_exact_for_every_day_of_the_month(self):
        for today in (date(2026, 3, 1), date(2026, 1, 1), date(2026, 12, 31), date(2028, 2, 1)):
            skills = CalcSkills(today=lambda today=today: today)
            for born in (date(1990, 3, 31), date(1990, 1, 31), date(1990, 5, 30), date(1990, 8, 29), date(1990, 2, 14)):
                said = skills.age_from_birthdate(born.isoformat())["say"]
                nxt = date(today.year, born.month, born.day)
                if nxt <= today:
                    nxt = date(today.year + 1, born.month, born.day)
                self.assertIn(f"next birthday is in {(nxt - today).days} days", said, f"{born} seen from {today}")

    def test_leap_day_birthday(self):
        skills = CalcSkills(today=lambda: date(2026, 12, 21))
        said = skills.age_from_birthdate("29 february 2000")["say"]
        self.assertIn("you are 26 years old", said)
        self.assertIn(f"next birthday is in {(date(2027, 2, 28) - date(2026, 12, 21)).days} days", said)
        skills = CalcSkills(today=lambda: date(2027, 12, 21))
        self.assertIn(
            f"next birthday is in {(date(2028, 2, 29) - date(2027, 12, 21)).days} days",
            skills.age_from_birthdate("29 february 2000")["say"],
        )

    def test_week_numbers_at_year_boundaries(self):
        for day, week, year, ordinal in (
            ("2026-12-31", 53, 2026, 365),  # 2026 starts on a Thursday, so it has 53 weeks
            ("2027-01-01", 53, 2026, 1),
            ("2027-01-03", 53, 2026, 3),
            ("2027-01-04", 1, 2027, 4),
            ("2024-12-30", 1, 2025, 365),
            ("2024-12-31", 1, 2025, 366),
            ("2021-01-03", 53, 2020, 3),
            ("2020-02-29", 9, 2020, 60),
            ("2025-01-01", 1, 2025, 1),
            ("2026-01-01", 1, 2026, 1),
        ):
            self.assertIn(f"is in week {week} of {year}, day {ordinal} of the year", self.say("week_number", day), day)

    def test_week_number_names_the_weekday_and_defaults_to_today(self):
        self.assertTrue(self.say("week_number").startswith("Monday 21 December 2026 is in week 52 of 2026, day 355"))
        self.assertTrue(self.say("week_number", "").startswith("Monday 21 December 2026"))
        self.assertTrue(self.say("week_number", "tomorrow").startswith("Tuesday 22 December 2026"))
        for text in ("2024-02-29", "2000-02-29", "1999-12-31"):
            parsed = date.fromisoformat(text)
            self.assertTrue(self.say("week_number", text).startswith(f"{calendar.day_name[parsed.weekday()]} "))

    def test_leap_years(self):
        for year, leap in (
            (1900, False),
            (2000, True),
            (2100, False),
            (2400, True),
            (2024, True),
            (2023, False),
            (2026, False),
            (1600, True),
            (1700, False),
            (4, True),
            (1, False),
        ):
            expected = f"{year} is a leap year." if leap else f"{year} is not a leap year."
            self.assertEqual(self.say("leap_year", str(year)), expected)
            self.assertEqual(calendar.isleap(year), leap)
        for year in range(1800, 2200):
            self.assertEqual(" is a leap year" in self.say("leap_year", str(year)), calendar.isleap(year), year)

    @staticmethod
    def working(days):
        return f"There {'is' if days == 1 else 'are'} {days} working {'day' if days == 1 else 'days'}"

    def test_business_days_between(self):
        for start, end, days in (
            ("2026-12-21", "2026-12-28", 5),  # Monday to the next Monday
            ("2026-12-25", "2026-12-28", 1),  # Friday to Monday counts the Friday only
            ("2026-12-26", "2026-12-27", 0),  # Saturday to Sunday
            ("2026-12-26", "2026-12-28", 0),
            ("2026-12-21", "2026-12-21", 0),
            ("2026-12-21", "2026-12-22", 1),
            ("2026-12-21", "2027-01-04", 10),
            ("2026-01-01", "2027-01-01", 261),  # 52 weeks and one extra Thursday
            ("2028-01-01", "2029-01-01", 260),  # a leap year starting on Saturday
        ):
            for a, b in ((start, end), (end, start)):  # the order does not matter
                self.assertIn(self.working(days), self.say("business_days_between", a, b), (a, b))
        self.assertIn(
            "from 21 December to 28 December 2026", self.say("business_days_between", "2026-12-28", "2026-12-21")
        )

    def test_business_days_match_brute_force_over_a_year(self):
        start = date(2026, 12, 28)
        for span in range(0, 60):
            end = start + timedelta(days=span)
            brute = sum(1 for k in range(span) if (start + timedelta(days=k)).weekday() < 5)
            self.assertIn(self.working(brute), self.say("business_days_between", str(start), str(end)))

    def test_add_business_days(self):
        for start, days, landing in (
            ("2026-12-25", "1", "Monday 28 December 2026"),
            ("2026-12-21", "5", "Monday 28 December 2026"),
            ("2026-12-21", "1", "Tuesday 22 December 2026"),
            ("2026-12-21", "-1", "Friday 18 December 2026"),
            ("2026-12-28", "-5", "Monday 21 December 2026"),
            ("2026-12-26", "0", "Saturday 26 December 2026"),
            ("2026-12-26", "1", "Monday 28 December 2026"),
            ("2026-12-27", "-1", "Friday 25 December 2026"),
            ("2026-12-21", "260", "Monday 20 December 2027"),
            ("2026-12-31", "1", "Friday 01 January 2027"),
        ):
            self.assertIn(f"That lands on {landing}", self.say("add_business_days", start, days), (start, days))

    def test_add_business_days_cannot_hang_or_overflow(self):
        for days in ("1000000000", "-1000000000", "9" * 30):
            started = time.monotonic()
            function = self.tools["add_business_days"].function
            reply = run_with_timeout(lambda days=days, function=function: function("2026-12-21", days))
            self.assertFalse(reply["verified"])
            self.assertLess(time.monotonic() - started, 2)
        with self.assertRaises(ValueError):  # runs off the end of the calendar
            self.tools["add_business_days"].function("9999-12-30", "50")
        with self.assertRaises(ValueError):
            self.tools["add_business_days"].function("0001-01-02", "-50")

    # Easter by Gauss's method (valid 1900 to 2099) as a second opinion on the Meeus algorithm in the skill
    @staticmethod
    def gauss_easter(year):
        a, b, c = year % 19, year % 4, year % 7
        d = (19 * a + 24) % 30
        e = (2 * b + 4 * c + 6 * d + 5) % 7
        day = 22 + d + e
        if day > 31:
            day -= 31
            if day == 26:
                day = 19
            elif day == 25 and d == 28 and e == 6 and a > 10:
                day = 18
            return date(year, 4, day)
        return date(year, 3, day)

    def test_easter_known_dates(self):
        for year, expected in (
            (2024, "Sunday 31 March"),
            (2025, "Sunday 20 April"),
            (2026, "Sunday 05 April"),
            (2027, "Sunday 28 March"),
            (2000, "Sunday 23 April"),
            (1900, "Sunday 15 April"),
            (2100, "Sunday 28 March"),
            (2038, "Sunday 25 April"),
            (1943, "Sunday 25 April"),
            (2285, "Sunday 22 March"),
        ):
            self.assertEqual(self.say("easter_date", str(year)), f"Easter Sunday in {year} is {expected}.")

    def test_easter_agrees_with_gauss_for_two_centuries(self):
        for year in range(1900, 2100):
            expected = self.gauss_easter(year)
            self.assertEqual(
                self.say("easter_date", str(year)),
                f"Easter Sunday in {year} is Sunday {expected:%d %B}.",
                year,
            )

    def test_easter_is_always_a_sunday_in_the_allowed_window(self):
        for year in range(1583, 4000):
            said = self.say("easter_date", str(year))
            found = datetime.strptime(re.search(r"is (\w+ \d+ \w+)\.", said)[1] + f" {year}", "%A %d %B %Y").date()
            self.assertEqual(found.weekday(), 6, year)
            self.assertTrue(date(year, 3, 22) <= found <= date(year, 4, 25), year)

    def test_easter_bad_years(self):
        for year in ("99999", "", "later"):
            with self.assertRaises(ValueError, msg=year):
                self.tools["easter_date"].function(year)
        for year in ("0", "-5", "1582", "1"):
            self.assertIn("start in 1583", self.refused("easter_date", year))
        self.assertIn("is Sunday 10 April", self.say("easter_date", "1583"))

    def test_moon_phase_on_known_dates(self):
        for day, phase in (
            ("2024-04-09", "new moon"),
            ("2024-01-11", "new moon"),
            ("2025-12-20", "new moon"),
            ("2024-04-24", "full moon"),
            ("2024-01-25", "full moon"),
            ("2025-12-04", "full moon"),
            ("2024-04-16", "first quarter"),
            ("2024-04-01", "last quarter"),
        ):
            self.assertIn(f"the moon is a {phase}", self.say("moon_phase", day), day)

    def test_moon_cycle_is_sane(self):
        seen = set()
        for offset in range(0, 60):
            day = date(2026, 1, 1) + timedelta(days=offset)
            said = self.say("moon_phase", str(day))
            seen.add(re.search(r"the moon is a ([a-z ]+),", said)[1])
            age = int(re.search(r"about (\d+) days", said)[1])
            self.assertTrue(0 <= age <= 29, said)
        self.assertEqual(
            seen,
            {
                "new moon",
                "waxing crescent",
                "first quarter",
                "waxing gibbous",
                "full moon",
                "waning gibbous",
                "last quarter",
                "waning crescent",
            },
        )
        a = self.say("moon_phase", "2026-03-03")
        b = self.say("moon_phase", str(date(2026, 3, 3) + timedelta(days=59)))  # two lunations later
        self.assertEqual(re.search(r"a ([a-z ]+),", a)[1], re.search(r"a ([a-z ]+),", b)[1])
        self.assertIn("2026", self.say("moon_phase"))
        for text in ("1900-01-01", "0001-01-01", "9999-12-31"):
            self.assertIn("the moon is a", self.say("moon_phase", text))

    def test_zodiac(self):
        for day, sign in (
            ("21 march", "Aries"),
            ("20 march", "Pisces"),
            ("15 august", "Leo"),
            ("25 december", "Capricorn"),
            ("1 january", "Capricorn"),
            ("31 december", "Capricorn"),
            ("14 february", "Aquarius"),
            ("10 june", "Gemini"),
            ("15 october", "Libra"),
            ("4 july", "Cancer"),
            ("29 february 2024", "Pisces"),
            ("10 may", "Taurus"),
            ("10 september", "Virgo"),
            ("10 november", "Scorpio"),
            ("10 december", "Sagittarius"),
        ):
            self.assertIn(f" is {sign}.", self.say("zodiac_sign", day), day)
        with self.assertRaises(ValueError):
            self.tools["zodiac_sign"].function("")

    def test_chinese_zodiac(self):
        for year, animal in (
            (2024, "Dragon"),
            (2025, "Snake"),
            (2026, "Horse"),
            (2027, "Goat"),
            (1900, "Rat"),
            (2020, "Rat"),
            (1996, "Rat"),
            (2000, "Dragon"),
            (2008, "Rat"),
            (2019, "Pig"),
        ):
            self.assertIn(f"{year} is the year of the {animal}", self.say("chinese_zodiac", str(year)))
        for year in range(1900, 2100):  # a twelve-year cycle
            self.assertEqual(
                re.search(r"year of the (\w+)", self.say("chinese_zodiac", str(year)))[1],
                re.search(r"year of the (\w+)", self.say("chinese_zodiac", str(year + 12)))[1],
            )

    def test_unix_timestamp(self):
        stamp = int(datetime(2026, 1, 1).timestamp())
        self.assertIn(f"is Unix timestamp {stamp}.", self.say("unix_timestamp", "2026-01-01"))
        self.assertIn("01 January 2026", self.say("unix_timestamp", "1 jan 2026"))
        self.assertIn("21 December 2026", self.say("unix_timestamp"))

    def test_unix_timestamp_before_1970_and_at_the_edges_does_not_crash(self):
        for text in ("1969-12-31", "1900-01-01", "0001-01-01", "9999-12-31"):
            said = self.say("unix_timestamp", text)
            found = int(re.search(r"Unix timestamp (-?\d+)\.", said)[1])
            expected = (date.fromisoformat(text) - date(1970, 1, 1)).days * 86400
            self.assertLessEqual(abs(found - expected), 15 * 3600, text)  # off by no more than the time zone


class ReviewFixTests(CalcCase):
    def test_every_zodiac_boundary_on_both_sides(self):
        last_days = (
            ((1, 19), "Capricorn", "Aquarius"),
            ((2, 18), "Aquarius", "Pisces"),
            ((3, 20), "Pisces", "Aries"),
            ((4, 19), "Aries", "Taurus"),
            ((5, 20), "Taurus", "Gemini"),
            ((6, 20), "Gemini", "Cancer"),
            ((7, 22), "Cancer", "Leo"),
            ((8, 22), "Leo", "Virgo"),
            ((9, 22), "Virgo", "Libra"),
            ((10, 22), "Libra", "Scorpio"),
            ((11, 21), "Scorpio", "Sagittarius"),
            ((12, 21), "Sagittarius", "Capricorn"),
        )
        for (month, day), before, after in last_days:
            last = date(2026, month, day)
            first = last + timedelta(days=1)
            self.assertIn(f" is {before}.", self.say("zodiac_sign", last.isoformat()), last)
            self.assertIn(f" is {after}.", self.say("zodiac_sign", first.isoformat()), first)
        for text, sign in (
            ("20 January", "Aquarius"),
            ("19 February", "Pisces"),
            ("20 April", "Taurus"),
            ("21 May", "Gemini"),
            ("21 June", "Cancer"),
            ("23 August", "Virgo"),
            ("23 September", "Libra"),
            ("23 October", "Scorpio"),
            ("22 November", "Sagittarius"),
            ("22 December", "Capricorn"),
        ):
            self.assertIn(f" is {sign}.", self.say("zodiac_sign", text), text)

    def test_loan_and_interest_rates_must_make_sense(self):
        for rate in ("-1", "-5.5", "-100"):
            with self.assertRaises(ValueError, msg=rate):
                self.tools["loan_payment"].function("1000", rate, "5")
        for rate in ("-100", "-150"):
            with self.assertRaises(ValueError, msg=rate):
                self.tools["compound_interest"].function("1000", rate, "5")
        self.assertIn(
            "grows to", self.say("compound_interest", "1000", "-50", "2")
        )  # shrinking money is fine above -100

    def test_a_minus_sign_is_never_dropped(self):
        for dash in ("\u2212", "\u2013", "\u2014"):
            self.assertEqual(self.say("percent_of", "10", f"{dash}50"), "10 percent of -50 is -5.")
        for text in ("1e5", "7:30", "2E3"):
            with self.assertRaises(ValueError, msg=text):
                self.tools["percent_of"].function("10", text)

    def test_singular_and_plural_wording(self):
        self.assertIn("is 1 hour and 1 minute", self.say("time_difference", "9:00", "10:01"))
        self.assertIn("is 0 hours and 1 minute", self.say("time_difference", "9:00", "9:01"))
        self.assertEqual(self.say("add_time", "12 am", "-25"), "That is 11:00 pm 2 days earlier.")
        self.assertEqual(self.say("add_time", "12 am", "-24"), "That is 12:00 am the day before.")
        self.assertIn("for 1 year, compounded 1 time a year", self.say("compound_interest", "100", "5", "1", "1"))
        self.assertIn("over 1 year", self.say("loan_payment", "100", "5", "1"))
        self.assertIn("uses 1 litre", self.say("fuel_cost", "100", "1", "2"))
        self.assertIn("an hour at 1 hour a week", self.say("hourly_to_salary", "10", "1"))
        self.assertIn("The sum of 1 number is 5.", self.say("sum_numbers", "5"))
        self.assertIn("in 1 month from", self.say("savings_goal", "100", "1"))
        self.assertIn(
            "you are 1 year old", CalcSkills(today=lambda: date(2026, 6, 1)).age_from_birthdate("1 may 2025")["say"]
        )

    def test_bmr_names_the_sex_it_used(self):
        self.assertIn("For a man, resting", self.say("bmr", "75", "180", "30", "male"))
        self.assertIn("For a woman, resting", self.say("bmr", "60", "165", "25", "female"))
        self.assertNotIn("assumed", self.say("bmr", "60", "165", "25", "female"))
        for sex in ("", "unsure", "x"):
            said = self.say("bmr", "60", "165", "25", sex)
            self.assertIn("For a woman", said)
            self.assertIn("I assumed female", said)

    def test_chinese_zodiac_refuses_years_before_one(self):
        for year in ("0", "-5", "-2000"):
            self.assertIn("year from 1", self.refused("chinese_zodiac", year))

    def test_replies_stay_short_whatever_is_said(self):
        for name, value in (
            ("roman_numeral", "M" * 1_000_000),
            ("base_convert", "9" * 4000),
            ("color_convert", "x" * 10**6),
            ("paper_size", "x" * 10**6),
            ("cooking_convert", "x" * 10**5),
        ):
            kwargs = {"cooking_convert": {"amount": "1", "from_unit": value, "to_unit": value}}.get(name)
            reply = self.tools[name].function(**kwargs) if kwargs else self.tools[name].function(value)
            self.assertLessEqual(len(reply["say"]), 330, name)
        self.assertLessEqual(len(self.say("roman_numeral", "I" * 1000)), 60)

    def test_a_clock_time_needs_a_real_hour_with_am_or_pm(self):
        for text in ("13 am", "0 pm", "13:00 pm", "0 am"):
            with self.assertRaises(ValueError, msg=text):
                self.tools["add_time"].function(text)


class ToolTableTests(CalcCase):
    SAMPLE = {
        "percent_of": ("15", "200"),
        "percent_change": ("80", "100"),
        "add_percent": ("100", "20"),
        "discount_price": ("80", "25"),
        "tip_amount": ("50",),
        "loan_payment": ("1000", "5", "2"),
        "compound_interest": ("1000", "5", "2"),
        "simple_interest": ("1000", "5", "2"),
        "savings_goal": ("1000", "5"),
        "hourly_to_salary": ("20",),
        "salary_to_hourly": ("40000",),
        "fuel_cost": ("100", "7", "1.5"),
        "grade_needed": ("80", "30", "85"),
        "sum_numbers": ("1 2 3",),
        "average_numbers": ("1 2 3",),
        "median_numbers": ("1 2 3",),
        "min_max_numbers": ("1 2 3",),
        "gcd_lcm": ("4", "6"),
        "prime_check": ("7",),
        "factorial": ("5",),
        "number_to_words": ("42",),
        "roman_numeral": ("42",),
        "base_convert": ("42",),
        "color_convert": ("red",),
        "paper_size": ("a4",),
        "bmi": ("70", "175"),
        "bmr": ("70", "175", "30"),
        "heart_rate_zones": ("30",),
        "pace_calculator": ("5", "30"),
        "wind_chill": ("-5", "20"),
        "recipe_scale": ("2", "4", "8"),
        "cooking_convert": ("1", "cup", "ml"),
        "add_time": ("9 am",),
        "time_difference": ("9 am", "5 pm"),
        "age_from_birthdate": ("1 may 1990",),
        "week_number": (),
        "leap_year": ("2024",),
        "business_days_between": ("2026-12-21", "2026-12-28"),
        "add_business_days": ("2026-12-21", "3"),
        "easter_date": ("2026",),
        "moon_phase": (),
        "zodiac_sign": ("1 may",),
        "chinese_zodiac": ("2026",),
        "unix_timestamp": (),
    }

    def test_every_tool_is_called_once_with_sample_arguments(self):
        self.assertEqual(set(self.SAMPLE), set(self.tools))
        for name, args in self.SAMPLE.items():
            reply = self.tools[name].function(*args)
            self.assertEqual(set(reply), {"say", "verified"}, name)
            self.assertTrue(reply["say"].strip(), name)
            self.assertTrue(reply["verified"], f"{name}: {reply['say']}")

    def test_required_fields_exist_and_validate(self):
        for name, tool in self.tools.items():
            self.assertTrue(tool.description.strip(), name)
            self.assertTrue(set(tool.required) <= set(tool.fields), name)
            self.assertTrue(all(kind == "string" for kind in tool.fields.values()), name)
            self.assertFalse(tool.approval, name)  # pure arithmetic never needs asking first
            tool.validate({field: "1" for field in tool.required})
            schema = tool.schema(name)
            self.assertEqual(schema["parameters"]["required"], list(tool.required))
            if tool.required:
                with self.assertRaises(ValueError):
                    tool.validate({})

    def test_actions_set_is_empty_because_nothing_changes_the_computer(self):
        self.assertEqual(CalcSkills.ACTIONS, set())

    def test_required_fields_are_the_leading_fields(self):
        for name, tool in self.tools.items():
            self.assertEqual(tuple(list(tool.fields)[: len(tool.required)]), tool.required, name)


class OddInputTests(CalcCase):
    def test_every_tool_survives_odd_values_in_every_field(self):
        started = time.monotonic()
        for name, tool in self.tools.items():
            for value in ODD_VALUES:
                for args in ({field: value for field in tool.fields}, {field: value for field in tool.required}):
                    try:
                        reply = run_with_timeout(lambda tool=tool, args=args: tool.function(**args), 15)
                    except ValueError:
                        continue
                    except AssertionError:
                        self.fail(f"{name} hung on {value[:30]!r}")
                    except Exception as error:  # noqa: BLE001
                        self.fail(f"{name}({value[:30]!r}) raised {type(error).__name__}: {error}")
                    self.assertIsInstance(reply["say"], str, name)
                    self.assertIsInstance(reply["verified"], bool, name)
        self.assertLess(time.monotonic() - started, 120)

    def test_none_for_a_field_is_a_value_error_or_a_reply(self):
        for name, tool in self.tools.items():
            try:
                reply = tool.function(**{field: None for field in tool.required}) if tool.required else tool.function()
            except ValueError:
                continue
            except Exception as error:  # noqa: BLE001
                self.fail(f"{name}(None) raised {type(error).__name__}: {error}")
            self.assertIsInstance(reply["say"], str)

    def test_huge_and_infinite_numbers_are_value_errors(self):
        for name, args in (
            ("prime_check", ("9" * 400,)),
            ("factorial", ("9" * 400,)),
            ("number_to_words", ("9" * 400,)),
            ("percent_of", ("9" * 400, "5")),
            ("loan_payment", ("9" * 400, "5", "5")),
            ("sum_numbers", ("1 " + "9" * 400,)),
            ("leap_year", ("9" * 400,)),
        ):
            with self.assertRaises(ValueError, msg=name):
                self.tools[name].function(*args)

    def test_division_by_zero_cases_never_leak_a_zero_division_error(self):
        for name, args in (
            ("percent_change", ("0", "5")),
            ("salary_to_hourly", ("100", "0")),
            ("recipe_scale", ("1", "0", "2")),
            ("pace_calculator", ("0", "5")),
            ("pace_calculator", ("5", "0")),
            ("savings_goal", ("100", "0")),
            ("gcd_lcm", ("0", "0")),
            ("loan_payment", ("100", "5", "0")),
            ("bmi", ("70", "0")),
        ):
            with contextlib.suppress(ValueError):
                self.tools[name].function(*args)

    def test_big_but_legal_numbers_stay_quick(self):
        started = time.monotonic()
        self.say("percent_of", "10", "9" * 300)
        self.say("compound_interest", "1000", "5", "1000", "365")
        self.say("gcd_lcm", "9" * 40, "7" * 40)
        self.say("base_convert", "9" * 4000, "10", "2")
        self.assertLess(time.monotonic() - started, 5)

    def test_unicode_digits_are_read_as_numbers(self):
        self.assertEqual(self.say("percent_of", "\u0661\u0660", "\u0662\u0660\u0660"), "10 percent of 200 is 20.")


class WiringTests(unittest.TestCase):
    """Names are unique across the five new packs and never shadow the older packs."""

    NEW = ("CalcSkills", "TextSkills", "TrackerSkills", "DecideSkills", "MachineSkills")

    def test_tool_names_are_unique_across_all_packs(self):
        recorded = {}
        originals = {}
        for cls in PACKS:
            originals[cls] = cls.tools

            def wrapper(self, original=cls.tools, cls=cls):
                made = original(self)
                recorded[cls.__name__] = sorted(made)
                return made

            cls.tools = wrapper
        try:
            with tempfile.TemporaryDirectory() as folder:
                merged = build_skills(Path(folder), TimerBoard())
        finally:
            for cls, original in originals.items():
                cls.tools = original
        self.assertEqual(set(recorded), {cls.__name__ for cls in PACKS})
        every = [name for names in recorded.values() for name in names]
        duplicates = sorted({name for name in every if every.count(name) > 1})
        self.assertEqual(duplicates, [], "tool names used by more than one pack")
        self.assertEqual(len(every), len(set(every)))
        self.assertEqual(set(merged), set(every))
        new_names = {name for pack in self.NEW for name in recorded[pack]}
        old_names = {name for pack, names in recorded.items() if pack not in self.NEW for name in names}
        self.assertEqual(new_names & old_names, set())
        self.assertGreaterEqual(len(new_names), 100)

    def test_every_new_tool_is_in_the_merged_table_with_valid_fields(self):
        with tempfile.TemporaryDirectory() as folder:
            merged = build_skills(Path(folder), TimerBoard())
            for pack in (CalcSkills(), *self._other_new_packs(folder)):
                for name, tool in pack.tools().items():
                    self.assertIn(name, merged)
                    self.assertTrue(set(tool.required) <= set(tool.fields), f"{name}: required not in fields")
                    self.assertTrue(re.fullmatch(r"[a-z][a-z0-9_]*", name), name)
                    self.assertLessEqual(len(name), 64, name)
                    for field in tool.fields:
                        self.assertTrue(re.fullmatch(r"[a-z][a-z0-9_]*", field), f"{name}.{field}")
            for name, tool in merged.items():
                tool.schema(name)

    @staticmethod
    def _other_new_packs(folder):
        from jarvis.tools.skills_decide import DecideSkills
        from jarvis.tools.skills_machine import MachineSkills
        from jarvis.tools.skills_text import TextSkills
        from jarvis.tools.skills_tracker import TrackerSkills

        return TextSkills(), TrackerSkills(folder), DecideSkills(), MachineSkills(shell=lambda script: "")

    def test_new_actions_are_part_of_the_merged_actions_and_exist(self):
        from jarvis.tools.skillpack import ACTIONS

        with tempfile.TemporaryDirectory() as folder:
            merged = build_skills(Path(folder), TimerBoard())
        self.assertLessEqual(ACTIONS, set(merged))
        self.assertIn("remove_entry", ACTIONS)
        self.assertTrue(merged["remove_entry"].approval)


if __name__ == "__main__":
    unittest.main()
