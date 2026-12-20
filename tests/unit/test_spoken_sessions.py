import tempfile
import unittest

from jarvis.agent.commands import match_command, match_window_command
from jarvis.tools.steering import Item, Steering


class SpokenSessionTests(unittest.TestCase):
    """Lines taken from longer spoken sessions that were once misread."""

    def test_each_line_reaches_the_right_tool(self):
        expected = {
            "new paragraph": "blank_lines", "delete the last word": "steer_key", "keep scrolling": "steer_scroll",
            "choose comedy": "steer_click", "play it": "steer_this", "play the next one": "steer_pick",
            "go up one level": "steer_key", "name it reports": "write_text", "select the first one": "steer_pick",
            "click number 3": "click_number"}
        for said, name in expected.items():
            with self.subTest(said=said):
                call = match_window_command(said, 1) or match_command(said)
                self.assertEqual(call and call.name, name)

    def test_a_heading_is_typed_without_the_words_that_ask_for_it(self):
        call = match_command("write a heading saying meeting notes")
        self.assertEqual((call.name, call.arguments["text"]), ("write_line", "meeting notes"))

    def test_the_next_one_is_still_known_after_playing_and_going_back(self):
        names = ("Lake", "House", "Story")
        cards = [Item(name, 100 + 300 * n, 500, 240, 150, "Button") for n, name in enumerate(names)]
        clicks = []

        class Screen:
            def items(self, handle, title):
                return cards

            def signature(self, handle, title):
                return title, frozenset(card.name for card in cards)

        class Mouse:
            def click(self, x, y):
                clicks.append(x)

        class Windows:
            def target(self):
                return {"handle": 1, "title": "Films - Google Chrome"}

            def title(self, handle):
                return "Films - Google Chrome"

        with tempfile.TemporaryDirectory() as folder:
            steering = Steering(folder, screen=Screen(), mouse=Mouse(), keys=None, windows=Windows(),
                                sleep=lambda seconds: None)
            steering.pick("third")
            steering._forget()  # what playing it does
            steering.pick("other")
        self.assertEqual(clicks, [700, 100])


if __name__ == "__main__":
    unittest.main()
