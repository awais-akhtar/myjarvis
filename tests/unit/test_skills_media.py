import inspect
import os
import tempfile
import unittest
from pathlib import Path

from PIL import Image

from jarvis.agent.commands import match_command, strip_address
from jarvis.agent.media_commands import match_media
from jarvis.tools.skills_media import MediaSkills, colour_name


class FakeWallpaper:
    def __init__(self, current=""):
        self.current = current

    def get(self):
        return self.current

    def set(self, path):
        self.current = path


class FakeLauncher:
    def __init__(self):
        self.up = set()

    def open(self, exe):
        self.up.add(exe)

    def close(self, exe):
        self.up.discard(exe)

    def running(self, exe):
        return exe in self.up


def picture(path, size=(40, 20), when=1000, mode="RGB"):
    path.parent.mkdir(parents=True, exist_ok=True)
    Image.new(mode, size, "red").save(path)
    os.utime(path, (when, when))
    return path


# The general router also claims these, so media rules have to be asked before it.
SHADOWED = {"copy a screenshot to my clipboard", "turn on the magnifier", "turn the magnifier off",
            "close the on screen keyboard", "restore my wallpaper"}

PHRASES = {
    "take a screenshot of this window": ("window_screenshot", {}),
    "screenshot the active window": ("window_screenshot", {}),
    "copy a screenshot to my clipboard": ("screenshot_to_clipboard", {}),
    "take a screenshot to the clipboard": ("screenshot_to_clipboard", {}),
    "what colour is under my mouse": ("pointer_colour", {}),
    "what color is this?": ("pointer_colour", {}),
    "resize the newest picture to 800 pixels wide": ("convert_image", {"name": "", "width": 800}),
    "resize cat.png to 50 percent": ("convert_image", {"name": "cat.png", "percent": 50}),
    "convert my latest photo to webp": ("convert_image", {"name": "", "format": "webp"}),
    "combine the last 3 pictures into a pdf": ("images_to_pdf", {"count": 3}),
    "combine a.png and b.jpg into one pdf": ("images_to_pdf", {"names": "a.png and b.jpg"}),
    "set my wallpaper to the newest picture": ("set_wallpaper", {"name": ""}),
    "set the wallpaper to beach": ("set_wallpaper", {"name": "beach"}),
    "make beach.jpg my wallpaper": ("set_wallpaper", {"name": "beach.jpg"}),
    "restore my wallpaper": ("set_wallpaper", {"name": "previous"}),
    "turn on the magnifier": ("accessibility_tool", {"tool": "magnifier", "action": "open"}),
    "turn the magnifier off": ("accessibility_tool", {"tool": "magnifier", "action": "close"}),
    "show the on-screen keyboard": ("accessibility_tool", {"tool": "keyboard", "action": "open"}),
    "close the on screen keyboard": ("accessibility_tool", {"tool": "keyboard", "action": "close"}),
    "picture info": ("image_info", {"name": ""}),
    "what size is the newest photo": ("image_info", {"name": ""}),
    "what are the dimensions of cat.png": ("image_info", {"name": "cat.png"}),
}


class MediaTests(unittest.TestCase):
    def setUp(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.tmp = Path(folder.name)
        self.copied = []
        self.skills = MediaSkills(
            self.tmp / "Pictures", self.tmp / "Downloads",
            window_capture=lambda: Image.new("RGB", (30, 10)), capture=lambda: Image.new("RGB", (50, 50)),
            pointer=lambda: ((1, 2), (255, 0, 0)),
            clipboard_image=lambda image: self.copied.append(image) or True,
            wallpaper=FakeWallpaper(), launcher=FakeLauncher(), settle=0)

    def test_screenshots_and_colour(self):
        skills = self.skills
        assert skills.window_screenshot()["verified"]
        assert skills.window_screenshot()["verified"]
        assert len(list((skills.pictures / "Jarvis").glob("window-*.png"))) == 2
        assert skills.screenshot_to_clipboard()["verified"] and self.copied[0].size == (50, 50)
        assert skills.pointer_colour()["say"] == "That is red, #FF0000."
        assert colour_name((250, 250, 250)) == "white"


    def test_convert_never_overwrites(self):
        skills = self.skills
        picture(skills.downloads / "old.png", when=1)
        source = picture(skills.pictures / "cat.png", when=2000, mode="RGBA")
        first = skills.convert_image(format="jpg", width=20)
        skills.convert_image("cat", format="jpg", width=20)
        assert first["verified"]
        with Image.open(skills.pictures / "Jarvis" / "cat.jpg") as made:
            assert made.size == (20, 10)
        assert (skills.pictures / "Jarvis" / "cat-2.jpg").is_file()
        before = source.read_bytes()
        skills.convert_image("cat.png", percent=50)
        assert source.read_bytes() == before
        with self.assertRaises(ValueError):
            skills.convert_image("cat.png")
        with self.assertRaises(ValueError):
            skills.convert_image("nothing.png", format="png")


    def test_ambiguous_name_and_info(self):
        skills = self.skills
        picture(skills.pictures / "trip1.png")
        picture(skills.downloads / "trip2.png", when=2000)
        with self.assertRaisesRegex(ValueError, "2 pictures"):
            skills.image_info("trip")
        assert "trip2.png is 40 by 20 pixels, PNG" in skills.image_info()["say"]


    def test_pdf(self):
        skills = self.skills
        picture(skills.pictures / "a.png")
        picture(skills.downloads / "b.jpg", when=2000)
        assert skills.images_to_pdf()["verified"]
        assert skills.images_to_pdf("a.png and b.jpg")["verified"]
        assert len(list((skills.pictures / "Jarvis").glob("*.pdf"))) == 2
        with self.assertRaises(ValueError):
            skills.images_to_pdf(count=3)


    def test_wallpaper_keeps_previous(self):
        skills = self.skills
        old = picture(self.tmp / "cache" / "old.jpg")
        skills.wallpaper.current = str(old)
        picture(skills.pictures / "new.png")
        result = skills.set_wallpaper("new")
        assert result["verified"] and skills.wallpaper.current.endswith("new.png")
        old.unlink()  # Windows overwrites its cache; the kept copy must still work
        assert skills.set_wallpaper("previous")["verified"]
        assert "previous-wallpaper" in skills.wallpaper.current


    def test_accessibility(self):
        skills = self.skills
        assert skills.accessibility_tool("magnifier")["verified"]
        assert "already open" in skills.accessibility_tool("magnifier")["say"]
        assert skills.accessibility_tool("magnifier", "close")["say"] == "Magnifier is closed."
        with self.assertRaises(ValueError):
            skills.accessibility_tool("narrator")


    def test_tools_match_signatures(self):
        skills = self.skills
        tools = skills.tools()
        assert tuple(tools) == skills.ACTIONS and len(tools) == 8
        for tool in tools.values():
            assert list(inspect.signature(tool.function).parameters) == list(tool.fields)
        assert tools["set_wallpaper"].approval is True


    def test_phrases_match_and_are_free(self):
        for phrase, expected in PHRASES.items():
            with self.subTest(phrase):
                call = match_media(strip_address(phrase))
                self.assertEqual((call.name, call.arguments), expected)
                self.assertEqual(match_command(strip_address(phrase)).name, expected[0])  # nothing older takes it

    def test_leaves_other_commands(self):
        for phrase in ("take a screenshot", "screenshot", "read my clipboard", "convert notes.txt to pdf",
                       "how big is cat.png", "open notepad", "set volume to 40", "turn narrator on",
                       "what's on my clipboard"):
            with self.subTest(phrase):
                self.assertIsNone(match_media(phrase))
