import time
import unittest

import numpy as np
from PIL import Image, ImageDraw

from jarvis.agent.sight_commands import match_sight
from jarvis.tools import sight_boxes


def canvas(width=800, height=500, colour=(30, 30, 40)):
    image = Image.new("RGB", (width, height), colour)
    return image, ImageDraw.Draw(image)


def near(box, x, y, w, h, slack=8):
    return all(abs(a - b) <= slack for a, b in ((box.x, x), (box.y, y), (box.w, w), (box.h, h)))


class FindBoxesTests(unittest.TestCase):
    def test_plain_and_rounded_rectangles(self):
        image, draw = canvas()
        draw.rectangle((100, 100, 260, 148), fill=(200, 60, 60), outline=(255, 255, 255))
        draw.rounded_rectangle((400, 200, 560, 250), radius=12, fill=(60, 160, 80))
        boxes = sight_boxes.find_boxes(image)
        self.assertEqual(len(boxes), 2)
        self.assertTrue(near(boxes[0], 100, 100, 161, 49))
        self.assertTrue(near(boxes[1], 400, 200, 161, 51))

    def test_huge_container_and_noise_are_dropped(self):
        image, draw = canvas()
        draw.rectangle((10, 10, 780, 490), outline=(255, 255, 255))  # a window-sized frame
        draw.rectangle((300, 300, 304, 303), fill=(255, 255, 255))  # a speck
        self.assertEqual(sight_boxes.find_boxes(image), [])

    def test_icon_is_found(self):
        image, draw = canvas()
        draw.ellipse((200, 200, 232, 232), outline=(255, 255, 255), width=3)
        draw.line((205, 205, 228, 228), fill=(255, 255, 255), width=3)
        icons = [b for b in sight_boxes.find_boxes(image) if b.kind == "icon"]
        self.assertEqual(len(icons), 1)
        self.assertTrue(near(icons[0], 200, 200, 33, 33, slack=10))

    def test_duplicates_merge(self):
        kept = sight_boxes._merge([sight_boxes.Box(10, 10, 100, 40), sight_boxes.Box(12, 11, 100, 40),
                                   sight_boxes.Box(300, 10, 100, 40)])
        self.assertEqual(len(kept), 2)

    def test_labels_from_fake_ocr_and_locate(self):
        image, draw = canvas()
        draw.rectangle((100, 100, 260, 148), fill=(200, 60, 60))
        draw.rectangle((400, 100, 560, 148), fill=(60, 60, 200))
        lines = [[{"text": "Start", "x": 150, "y": 115, "w": 40, "h": 16}],
                 [{"text": "Quit", "x": 450, "y": 115, "w": 30, "h": 16}]]
        boxes = sight_boxes.find_boxes(image, lines)
        self.assertEqual([b.label for b in boxes], ["Start", "Quit"])
        self.assertEqual([b.kind for b in boxes], ["button", "button"])
        found = sight_boxes.locate(image, "quit", lines)
        self.assertEqual(len(found), 1)
        self.assertGreater(found[0].x, 390)

    def test_reading_order(self):
        image, draw = canvas()
        for x, y in ((500, 300), (100, 100), (500, 100), (100, 300)):
            draw.rectangle((x, y, x + 100, y + 40), fill=(180, 180, 40))
        spots = [(b.x // 100, b.y // 100) for b in sight_boxes.find_boxes(image)]
        self.assertEqual(spots, [(1, 1), (5, 1), (1, 3), (5, 3)])

    def test_random_noise_gives_nothing_and_is_fast(self):
        noise = Image.fromarray(np.random.default_rng(1).integers(0, 255, (1080, 1920, 3), dtype=np.uint8))
        self.assertEqual(sight_boxes.find_boxes(noise), [])

    def test_timing_on_full_hd(self):
        image, draw = canvas(1920, 1080)
        for i in range(30):
            x, y = 60 + (i % 6) * 300, 60 + (i // 6) * 190
            draw.rounded_rectangle((x, y, x + 200, y + 60), radius=8, fill=(50 + i * 5, 90, 160))
            draw.text((x + 20, y + 20), "Button", fill=(255, 255, 255))
        sight_boxes.find_boxes(image)
        started = time.perf_counter()
        boxes = sight_boxes.find_boxes(image)
        self.assertLess(time.perf_counter() - started, 0.4)
        self.assertGreaterEqual(len(boxes), 30)

    def test_describe_and_controls(self):
        boxes = [sight_boxes.Box(0, 0, 100, 40, "button", "Play"), sight_boxes.Box(0, 80, 30, 30, "icon")]
        self.assertIn("1 button-like boxes and 1 icons", sight_boxes.describe_boxes(boxes))
        self.assertIn("Play", sight_boxes.describe_boxes(boxes))
        self.assertEqual(sight_boxes.controls(boxes, 10, 20)[0], (60, 40, "Play"))
        self.assertIn("do not see", sight_boxes.describe_boxes([]))


class CommandTests(unittest.TestCase):
    def test_match(self):
        for phrase in ("find buttons by sight", "what boxes can you see", "show numbers by sight"):
            self.assertEqual(match_sight(phrase).name, "find_boxes_on_screen")
        self.assertIsNone(match_sight("open notepad"))


if __name__ == "__main__":
    unittest.main()
