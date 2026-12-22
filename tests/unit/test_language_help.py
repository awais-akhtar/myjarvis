import unittest

from jarvis.agent.commands import match_command
from jarvis.agent.skill_commands import match_skills
from jarvis.tools.language_help import LanguageHelper


class Box:
    def __init__(self, selected="", clipboard="my clipboard"):
        self.selected, self.clipboard, self.typed = selected, clipboard, []

    def press(self, key, count=1):
        if key == "ctrl+c" and self.selected:
            self.clipboard = self.selected

    def get(self):
        return self.clipboard

    def set(self, text):
        self.clipboard = text


def helper(box, reply="Salam, aap kaise hain?", prompts=None):
    def compose(prompt):
        (prompts if prompts is not None else []).append(prompt)
        return reply
    return LanguageHelper(compose, keyboard=box, clipboard=box, target=lambda: {"handle": 1},
                          typer=lambda handle, text: box.typed.append(text), sleep=lambda s: None)


class LanguageHelpTests(unittest.TestCase):
    def test_translates_the_selection_and_puts_the_answer_on_the_clipboard(self):
        box, prompts = Box(selected="Hello, how are you?"), []
        result = helper(box, prompts=prompts).work_on_text("translate", language="urdu")
        self.assertTrue(result["verified"])
        self.assertIn("Urdu", prompts[0])
        self.assertIn("Hello, how are you?", prompts[0])
        self.assertEqual(box.clipboard, "Salam, aap kaise hain?")

    def test_with_nothing_selected_the_clipboard_is_used_and_not_overwritten_by_the_selection(self):
        box = Box(selected="", clipboard="Good morning")
        prompts = []
        helper(box, prompts=prompts).work_on_text("summarize")
        self.assertIn("Good morning", prompts[0])

    def test_replace_types_over_the_selection_and_leaves_the_clipboard(self):
        box = Box(selected="teh cat")
        result = helper(box, reply="Sure, here you go:\nthe cat").work_on_text("fix", replace=True)
        self.assertEqual(box.typed, ["the cat"])
        self.assertTrue(result["verified"])

    def test_it_says_when_there_is_nothing_to_work_on_or_the_language_is_missing(self):
        self.assertFalse(helper(Box(selected="", clipboard="")).work_on_text("explain")["verified"])
        self.assertFalse(helper(Box(selected="hi")).work_on_text("translate")["verified"])
        self.assertFalse(helper(Box(selected="hi"), reply="").work_on_text("explain")["verified"])

    def test_spoken_orders_beat_the_old_translate_site_rule(self):
        call = match_skills("translate this to Urdu")
        self.assertEqual((call.name, call.arguments["language"]), ("text_help", "urdu"))
        self.assertEqual(match_skills("summarize what I selected").arguments["action"], "summarize")
        self.assertEqual(match_skills("make this more polite").arguments["style"], "polite")
        self.assertTrue(match_skills("translate this to french and replace it").arguments["replace"])
        self.assertEqual(match_command("translate hello to french").name, "open_url")


if __name__ == "__main__":
    unittest.main()
