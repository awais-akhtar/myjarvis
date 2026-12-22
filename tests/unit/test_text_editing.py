import unittest

from jarvis.agent.commands import match_window_command
from jarvis.agent.editing_commands import match_editing
from jarvis.agent.skill_commands import match_skills
from jarvis.tools.text_editing import TextEditor, choose_span, spans

TEXT = "Hello there. This is the second sentence! And the third one?\n\nNew paragraph here. It ends now."


class FakeEditor:
    """A text box that obeys the same keys, so the caret arithmetic is tested for real."""

    def __init__(self, text):
        self.text, self.caret, self.anchor, self.clipboard = text, 0, 0, "old clipboard"

    def span(self):
        return min(self.caret, self.anchor), max(self.caret, self.anchor)

    def press(self, key, count=1):
        for _ in range(count):
            lo, hi = self.span()
            if key == "ctrl+a":
                self.anchor, self.caret = 0, len(self.text)
            elif key == "ctrl+c":
                self.clipboard = self.text[lo:hi]
            elif key == "ctrl+x":
                self.clipboard = self.text[lo:hi]
                self.text, self.caret = self.text[:lo] + self.text[hi:], lo
                self.anchor = self.caret
            elif key == "ctrl+home":
                self.caret = self.anchor = 0
            elif key == "ctrl+end":
                self.caret = self.anchor = len(self.text)
            elif key == "right":
                self.caret = self.anchor = min(len(self.text), hi if lo != hi else self.caret + 1)
            elif key == "left":
                self.caret = self.anchor = max(0, lo if lo != hi else self.caret - 1)
            elif key == "shift+right":
                self.caret = min(len(self.text), self.caret + 1)
            elif key == "shift+left":
                self.caret = max(0, self.caret - 1)
            elif key == "delete":
                self.text = self.text[:lo] + self.text[hi:] if lo != hi else self.text[:lo] + self.text[lo + 1:]
                self.caret = self.anchor = lo
            elif key == "ctrl+b":
                self.bolded = self.text[lo:hi]

    def get(self):
        return self.clipboard

    def set(self, text):
        self.clipboard = text

    def type(self, handle, text):
        lo, hi = self.span()
        self.text = self.text[:lo] + text + self.text[hi:]
        self.caret = self.anchor = lo + len(text)


def editor(text=TEXT):
    box = FakeEditor(text)
    return box, TextEditor(keyboard=box, clipboard=box, target=lambda: {"handle": 1, "title": "Notes"},
                           typer=box.type, refuse_if=lambda: "", sleep=lambda s: None)


class TextEditingTests(unittest.TestCase):
    def test_spans_find_the_parts_of_the_text(self):
        words = [TEXT[a:b] for a, b in spans(TEXT, "sentence")]
        self.assertEqual(words, ["Hello there.", "This is the second sentence!", "And the third one?",
                                 "New paragraph here.", "It ends now."])
        self.assertEqual([TEXT[a:b] for a, b in spans(TEXT, "paragraph")][1], "New paragraph here. It ends now.")
        self.assertEqual(TEXT[slice(*choose_span(TEXT, "sentence", "last", 2))], "New paragraph here. It ends now.")
        self.assertEqual(TEXT[slice(*choose_span(TEXT, "word", "third"))], "This")

    def test_selecting_and_copying_the_last_sentence_keeps_the_clipboard_for_select_only(self):
        box, tool = editor()
        result = tool.edit_text("select", "sentence", "last")
        self.assertTrue(result["verified"], result)
        self.assertEqual(box.text[slice(*box.span())], "It ends now.")
        self.assertEqual(box.clipboard, "old clipboard")
        self.assertTrue(tool.edit_text("copy", "paragraph", "first")["verified"])
        self.assertTrue(box.clipboard.startswith("Hello there."))

    def test_delete_and_cut_remove_exactly_the_span(self):
        box, tool = editor()
        tool.edit_text("delete", "sentence", "second")
        self.assertNotIn("second sentence", box.text)
        self.assertTrue(box.text.startswith("Hello there.  And the third one?"))
        box2, tool2 = editor()
        tool2.edit_text("cut", "line", "last")
        self.assertEqual(box2.clipboard, "New paragraph here. It ends now.")
        self.assertTrue(box2.text.endswith("one?\n\n"))

    def test_replace_changes_every_match_from_the_end(self):
        box, tool = editor("the plan is the plan, and the plan wins")
        result = tool.edit_text("replace", target="plan", new="budget")
        self.assertEqual(box.text, "the budget is the budget, and the budget wins", result)
        self.assertIn("3", result["say"])

    def test_nothing_is_changed_when_the_selection_does_not_match(self):
        box, tool = editor()
        original = box.press

        def broken(key, count=1):  # a window that moves the caret differently than expected
            original("right" if key.startswith("shift+") else key, count)
        box.press = broken
        result = tool.edit_text("delete", "sentence", "last")
        self.assertFalse(result["verified"])
        self.assertEqual(box.text, TEXT)

    def test_missing_things_are_said_not_guessed(self):
        box, tool = editor()
        self.assertFalse(tool.edit_text("select", "paragraph", "fifth")["verified"])
        self.assertFalse(tool.edit_text("replace", target="zebra", new="x")["verified"])
        self.assertEqual(box.text, TEXT)

    def test_spoken_phrases(self):
        for said, expected in (
                ("select the last sentence", {"action": "select", "part": "sentence", "which": "last"}),
                ("copy the second paragraph", {"action": "copy", "part": "paragraph", "which": "second"}),
                ("delete the last two sentences", {"action": "delete", "part": "sentence", "which": "last",
                                                    "count": 2}),
                ("highlight the first line", {"action": "select", "part": "line", "which": "first"}),
                ("make the last sentence bold", {"action": "bold", "part": "sentence"}),
                ("replace budget with forecast", {"action": "replace", "target": "budget", "new": "forecast"}),
                ("select the word budget", {"action": "select", "target": "budget"}),
                ("go to the end of the document", {"action": "move", "part": "end of document"})):
            with self.subTest(said=said):
                call = match_editing(said)
                self.assertEqual(call.name, "edit_text")
                for key, value in expected.items():
                    self.assertEqual(call.arguments[key], value)

    def test_older_commands_keep_their_meaning(self):
        self.assertEqual(match_skills("delete the last word").name, "steer_key")
        self.assertEqual(match_window_command("zoom in", 1).name, "press_key")


if __name__ == "__main__":
    unittest.main()
