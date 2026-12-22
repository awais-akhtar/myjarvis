"""Models often send a number for a text field or a null for an optional one; the tool tidies that and says why else."""
import unittest

from jarvis.tools.base import Tool


def tool(**kwargs):
    return Tool("A tool.", lambda **a: a, {"bill": "string", "people": "string", "count": "integer", "on": "boolean"},
                **kwargs)


class ValidateTests(unittest.TestCase):
    def test_a_number_for_a_text_field_is_written_out(self):
        args = {"bill": 85, "people": 2.5}
        tool(required=("bill",)).validate(args)
        self.assertEqual(args, {"bill": "85", "people": "2.5"})

    def test_a_whole_float_has_no_trailing_zero(self):
        args = {"bill": 250.0}
        tool().validate(args)
        self.assertEqual(args, {"bill": "250"})

    def test_null_counts_as_not_given_for_an_optional_field(self):
        args = {"bill": "10", "people": None}
        tool(required=("bill",)).validate(args)
        self.assertEqual(args, {"bill": "10"})

    def test_null_for_a_required_field_is_reported_as_needed(self):
        with self.assertRaisesRegex(ValueError, "needed: bill"):
            tool(required=("bill",)).validate({"bill": None})

    def test_unknown_names_are_refused_with_the_names_the_tool_takes(self):
        with self.assertRaisesRegex(ValueError, r"not accepted: numbers.*takes: bill, people"):
            tool().validate({"numbers": "1 2"})

    def test_a_wrong_type_says_what_was_expected(self):
        with self.assertRaisesRegex(ValueError, "Invalid type for count: expected integer"):
            tool().validate({"count": "three"})
        with self.assertRaisesRegex(ValueError, "Invalid type for bill: expected text"):
            tool().validate({"bill": ["10"]})

    def test_a_boolean_is_not_taken_for_a_number_or_text(self):
        with self.assertRaises(ValueError):
            tool().validate({"bill": True})
        with self.assertRaises(ValueError):
            tool().validate({"count": True})

    def test_correct_arguments_are_untouched(self):
        args = {"bill": "10", "count": 3, "on": False}
        tool().validate(args)
        self.assertEqual(args, {"bill": "10", "count": 3, "on": False})


if __name__ == "__main__":
    unittest.main()
