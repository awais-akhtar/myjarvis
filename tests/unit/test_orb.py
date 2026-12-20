"""The orb's pictures and which of them each status calls for."""
import io
import unittest

from PIL import Image

from jarvis.app.orb_render import FRAMES, render_frame
from jarvis.app.voice_orb import KEY, state_of


def picture(*args, **kwargs):
    return Image.open(io.BytesIO(render_frame(*args, **kwargs))).convert("RGB")


class OrbTests(unittest.TestCase):
    def test_status_lines_choose_the_look(self):
        for status, state in (("Listening", "listening"), ("Speaking", "busy"), ("Paused", "paused"),
                              ("Ready · click", "idle")):
            self.assertEqual(state_of(status), state)

    def test_sphere_is_lit_and_the_sequence_loops(self):
        image = picture(0, 80)
        self.assertEqual(image.size, (80, 80))
        self.assertGreater(sum(image.getpixel((40, 40))), sum(image.getpixel((1, 1))) + 150)
        self.assertEqual(render_frame(0, 64), render_frame(FRAMES, 64))
        self.assertNotEqual(render_frame(0, 64), render_frame(FRAMES // 3, 64))

    def test_floating_orb_keeps_its_surroundings_see_through(self):
        image = picture(5, 80, keyed=True, background=KEY)
        self.assertEqual(image.getpixel((1, 1)), KEY)


if __name__ == "__main__":
    unittest.main()
