"""Mouse work aimed by sight, numbered labels, and numbers said as words."""
import unittest
from unittest.mock import MagicMock, patch

from jarvis.agent.commands import match_command, strip_address
from jarvis.agent.spoken_numbers import as_digits
from jarvis.tools import pointing


def setUpModule():
    """These tests cover reading the picture, so the accessibility tree is taken to know nothing."""
    from unittest import mock
    for target, value in (("jarvis.tools.screenmap.find", []), ("jarvis.tools.screenmap.mentions", False),
                          ("jarvis.tools.screenmap.clickable", [])):
        patcher = mock.patch(target, return_value=value)
        patcher.start()
        unittest.addModuleCleanup(patcher.stop)


class SpokenNumberTests(unittest.TestCase):
    def test_quantities_become_digits(self):
        for said, meant in (("set volume to fifty", "set volume to 50"),
                            ("set the brightness to seventy five percent", "set the brightness to 75 percent"),
                            ("set a timer for ten minutes", "set a timer for 10 minutes"),
                            ("make a six slide presentation about bees", "make a 6 slide presentation about bees"),
                            ("click number twenty-one", "click number 21"), ("volume one hundred", "volume 100")):
            with self.subTest(said=said):
                self.assertEqual(as_digits(said), meant)

    def test_ordinary_words_and_quotes_are_left_alone(self):
        for text in ("open One Note", "tell me one thing", "type 'ten minutes'"):
            self.assertEqual(as_digits(text), text)

    def test_every_command_hears_them(self):
        self.assertEqual(match_command(strip_address("Jarvis, set volume to fifty")).arguments, {"level": 50})


class PointingCommandTests(unittest.TestCase):
    def test_spoken_mouse_commands(self):
        for said, tool, arguments in (
                ("double click the word Report", "point_at", {"text": "Report", "action": "double"}),
                ("right click on Downloads", "point_at", {"text": "Downloads", "action": "right"}),
                ("hover over File", "point_at", {"text": "File", "action": "move"}),
                ("click the second Reply on screen", "point_at",
                 {"text": "Reply", "action": "click", "which": "second"}),
                ("click number 7", "click_number", {"number": 7, "action": "click"}),
                ("show numbers", "show_numbers", {}),
                ("drag Notes to Archive on screen", "drag_text", {"source": "Notes", "target": "Archive"}),
                ("scroll down until you see Contact us", "scroll_until",
                 {"text": "Contact us", "direction": "down"}),
                ("scroll up until Summary appears", "scroll_until", {"text": "Summary", "direction": "up"})):
            with self.subTest(said=said):
                call = match_command(said)
                self.assertEqual((call.name, call.arguments), (tool, arguments))

    def test_a_plain_click_still_means_the_control(self):
        call = match_command("click Save")
        self.assertTrue(call is None or call.name != "point_at")


class PointingTests(unittest.TestCase):
    def test_which_one_is_needed_when_there_are_several(self):
        with patch.object(pointing, "_places", return_value=[(1, 1), (2, 2)]):
            self.assertEqual(pointing._one("x", 0, "last"), (2, 2))
            with self.assertRaisesRegex(ValueError, "first, second or last"):
                pointing._one("x", 0)
            with self.assertRaisesRegex(ValueError, "no third"):
                pointing._one("x", 0, "third")

    def test_scrolling_stops_when_the_page_stops_moving(self):
        image = MagicMock(width=100, height=100)
        line = [{"text": "end", "x": 0, "y": 0, "w": 1, "h": 1}]
        with patch.object(pointing, "scroll") as wheel, patch("time.sleep"), \
                patch.object(pointing.reading, "_target", return_value=1), \
                patch.object(pointing.reading, "_capture", return_value=(image, (0, 0))), \
                patch.object(pointing.reading, "_png", return_value=b""), \
                patch.object(pointing.reading, "recognise", return_value=[line]), \
                self.assertRaisesRegex(ValueError, "did not find"):
            pointing.scroll_until("missing")
        self.assertEqual(wheel.call_count, 2)

    def test_a_number_must_have_been_shown(self):
        with patch.object(pointing, "_numbered", []), self.assertRaisesRegex(ValueError, "show numbers"):
            pointing.click_number(1)


if __name__ == "__main__":
    unittest.main()
