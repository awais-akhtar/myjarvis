"""The outline around the control Jarvis is about to use: where it goes, and that asking for one never blocks."""
import sys
import unittest
from unittest.mock import patch

from jarvis.tools import highlight

SCREEN = (1920, 1080)


class BoxTests(unittest.TestCase):
    def test_the_outline_has_a_margin_around_the_control(self):
        self.assertEqual(highlight.box(100, 200, 300, 260, SCREEN), (96, 196, 208, 68))

    def test_it_stays_on_the_screen(self):
        x, y, width, height = highlight.box(0, 0, 1700, 900, SCREEN)
        self.assertEqual((x, y), (0, 0))
        self.assertLessEqual(x + width, SCREEN[0])
        self.assertLessEqual(y + height, SCREEN[1])

    def test_a_speck_and_a_whole_screen_are_not_drawn(self):
        self.assertIsNone(highlight.box(10, 10, 12, 12, SCREEN))
        self.assertIsNone(highlight.box(0, 0, 1920, 1080, SCREEN))

    def test_a_long_label_is_cut_and_whitespace_is_tidied(self):
        self.assertEqual(highlight.caption("Save\n  as   draft"), "Save as draft")
        self.assertEqual(len(highlight.caption("x" * 500)), highlight.LABEL_CHARS)


class StartTests(unittest.TestCase):
    def test_it_starts_its_own_process_and_does_not_wait(self):
        with patch("jarvis.tools.highlight.subprocess.Popen") as popen:
            highlight.show_box(10, 20, 110, 70, "Send")
        command = popen.call_args.args[0]
        self.assertEqual(command[0], sys.executable)
        self.assertEqual(command[-5:], ["10", "20", "110", "70", "Send"])
        self.assertIn("jarvis.tools.highlight", command)

    def test_a_missing_interpreter_is_ignored(self):
        with patch("jarvis.tools.highlight.subprocess.Popen", side_effect=OSError):
            highlight.show_box(10, 20, 110, 70)


if __name__ == "__main__":
    unittest.main()
