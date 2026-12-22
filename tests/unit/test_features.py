"""Rule-based answers and system tools that need no model."""
import unittest
from datetime import datetime
from unittest.mock import patch

from jarvis.agent.commands import match_command
from jarvis.agent.personal import handle_personal
from jarvis.tools import system
from jarvis.util.arithmetic import calculate
from jarvis.util.convert import convert

NOW = datetime(2026, 12, 17, 9, 0).astimezone()


class ConversionTests(unittest.TestCase):
    def test_units_temperatures_and_reversed_questions(self):
        cases = {"convert 5 km to miles": "5 km is 3.10686 miles",
                 "100 fahrenheit to celsius": "100 fahrenheit is 37.7778 celsius",
                 "how many cups in 2 litres": "2 litres is 8.45351 cups", "2 gb to mb": "2 gb is 2048 mb"}
        for text, answer in cases.items():
            with self.subTest(text):
                self.assertEqual(convert(text), answer)

    def test_unknown_or_mismatched_units_are_not_answered(self):
        for text in ("5 apples to pears", "5 km to kg", "hello"):
            with self.subTest(text):
                self.assertIsNone(convert(text))


class DateAndChanceTests(unittest.TestCase):
    def test_days_until(self):
        ask = lambda text: handle_personal(text, None, NOW)  # noqa: E731
        self.assertEqual(ask("how many days until christmas"), "8 days until Friday, 25 December 2026.")
        self.assertEqual(ask("days until 1 january 2027"), "15 days until Friday, 01 January 2027.")
        self.assertEqual(ask("how many days until december 17"), "That is today.")
        self.assertIsNone(ask("how many days until payday"))

    def test_chance_answers_stay_in_range(self):
        self.assertIn(handle_personal("flip a coin", None), {"Heads.", "Tails."})
        for _ in range(20):
            self.assertIn(handle_personal("roll a die", None), {f"You rolled a {n}." for n in range(1, 7)})
            self.assertIn(handle_personal("pick a number between 9 and 3", None), {f"{n}." for n in range(3, 10)})

    def test_arithmetic_accepts_only_numbers(self):
        self.assertEqual(calculate("2 to the power of 10"), "2 to the power of 10 = 1024")
        for text in ("__import__('os')", "2 ** 9999", "open"):
            with self.subTest(text):
                self.assertIsNone(calculate(text))


class SystemCommandTests(unittest.TestCase):
    def test_routing(self):
        cases = {
            "what's on my clipboard": ("clipboard", {"action": "read"}),
            "clear the clipboard": ("clipboard", {"action": "clear"}),
            "copy 'hello world' to my clipboard": ("clipboard", {"action": "set", "text": "hello world"}),
            "turn the brightness up": ("brightness", {"action": "up"}),
            "make the screen dimmer": ("brightness", {"action": "down"}),
            "set brightness to 40 percent": ("brightness", {"action": "set", "level": 40}),
            "open downloads": ("open_folder", {"name": "downloads"}),
            "open my documents folder": ("open_folder", {"name": "documents"}),
        }
        for text, (tool, arguments) in cases.items():
            with self.subTest(text):
                call = match_command(text)
                self.assertEqual((call.name, call.arguments), (tool, arguments))

    def test_text_reaches_powershell_only_through_the_environment(self):
        with patch("jarvis.tools.child_process.run") as run:
            run.return_value.returncode, run.return_value.stdout = 0, "x"
            system.clipboard("set", "'; Remove-Item C:\\* #")
        script = run.call_args_list[0].args[0][-1]
        self.assertEqual(script, "Set-Clipboard -Value $env:JARVIS_TEXT")
        self.assertIn("Remove-Item", run.call_args_list[0].kwargs["env"]["JARVIS_TEXT"])

    def test_unknown_actions_and_folders_are_refused(self):
        for call in (lambda: system.clipboard("steal"), lambda: system.open_folder("windows"),
                     lambda: system.system_info("passwords")):
            with self.subTest(call), self.assertRaises(ValueError):
                call()


if __name__ == "__main__":
    unittest.main()
