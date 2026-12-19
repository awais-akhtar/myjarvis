"""Tests for local vision protocol and desktop targeting."""
import json
import unittest
from types import SimpleNamespace
from unittest.mock import patch

from PIL import Image

from jarvis.models.protocol import decode_reply, format_messages
from jarvis.models.vision import VisionModel
from jarvis.tools.control_session import ControlSession
from jarvis.tools.screen import ScreenSession


class VisionTests(unittest.TestCase):
    def test_flat_and_structured_tool_requests(self):
        tools = [{"name": "screen_click"}]
        for payload in ({"action": "screen_click", "x": 10},
                        {"action": "tool", "name": "screen_click", "arguments": {"x": 10}}):
            call = decode_reply(json.dumps(payload), tools).calls[0]
            self.assertEqual(call.arguments, {"x": 10})

    def test_unknown_tool_rejected(self):
        with self.assertRaises(RuntimeError):
            decode_reply('{"action":"delete_everything"}', [])

    def test_visual_content_preserved(self):
        image = [{"type": "image_url", "image_url": {"url": "data:image/png;base64,AA=="}}]
        formatted = format_messages([{"role": "user", "content": image}], [])
        self.assertEqual(formatted[-1]["content"], image)

    def test_routine_policy_requires_real_target(self):
        controls = ControlSession()
        controls.routine_enabled = True
        self.assertFalse(controls.requires_named_approval({"name": "Search", "action": "set_text"}))
        self.assertTrue(controls.requires_named_approval({"name": "Send", "action": "invoke"}))
        self.assertTrue(controls.requires_named_approval({"name": "", "action": "focus"}))

    def test_screen_requires_snapshot(self):
        screen = ScreenSession(ControlSession())
        with self.assertRaises(ValueError):
            screen.click("expired", 10, 10, "Search")

    def test_local_server_response(self):
        model = VisionModel()
        response = {"choices": [{"message": {"content": '{"action":"answer","text":"Ready"}'}}]}
        with patch.object(model, "start"), patch("jarvis.models.vision.post", return_value=response):
            self.assertEqual(model.complete([{"role": "user", "content": "Hi"}], []).text, "Ready")

    @patch("jarvis.tools.reading.recognise", return_value=[])
    def test_visual_click_when_uia_is_unavailable(self, _ocr):
        screen = ScreenSession(ControlSession())
        screen.snapshot = "s1"
        screen.image = Image.new("RGB", (100, 100), "white")
        screen.size = (100, 100)
        with patch("pywinauto.Desktop") as provider, patch.object(
                screen, "click", return_value={"performed": "click"}) as click:
            provider.return_value.from_point.side_effect = RuntimeError("No accessible element")
            result = screen.locate_click("s1", "Find", lambda _image, _label, w, h: (w // 2, h // 2))
        self.assertEqual(result["performed"], "click")
        click.assert_called_once_with("s1", 50, 50, "Find")

    def test_ocr_disagreement_blocks_visual_click(self):
        screen = ScreenSession(ControlSession())
        screen.snapshot = "s1"
        screen.image = Image.new("RGB", (300, 200), "white")
        screen.size = screen.image.size
        words = [[{"text": "Find", "x": 5, "y": 5, "w": 24, "h": 15}]]
        with patch("jarvis.tools.reading.recognise", return_value=words), patch.object(screen, "click") as click:
            with self.assertRaisesRegex(ValueError, "disagree"):
                screen.locate_click("s1", "Find", lambda *_: (150, 100))
            click.assert_not_called()

    def test_visual_label_mismatch_still_blocks(self):
        target = SimpleNamespace(control_type="Button", name="Delete")
        with patch("pywinauto.Desktop") as provider:
            provider.return_value.from_point.return_value.element_info = target
            with self.assertRaisesRegex(ValueError, "different accessible label"):
                ScreenSession._check_accessible_label(50, 50, "Find")

    def test_visual_coordinates_must_be_inside_observation(self):
        screen = ScreenSession(ControlSession())
        screen.snapshot = "s1"
        screen.image = Image.new("RGB", (100, 100), "white")
        screen.size = (100, 100)
        with self.assertRaisesRegex(ValueError, "outside the screenshot"):
            screen.locate_click("s1", "Find", lambda *_: (200, 200))
