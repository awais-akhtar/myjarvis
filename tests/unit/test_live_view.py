"""Desktop view routing and privacy boundaries without sampling a real screen."""
import threading
import unittest
from unittest.mock import Mock, patch

from jarvis.agent.commands import match_command, strip_address
from jarvis.app.live_view import LiveView, fit


class LiveViewTests(unittest.TestCase):
    def setUp(self):
        self.app = Mock()
        self.app.agent.tools = {}
        self.app.agent.stop.event = threading.Event()
        self.app.root.after.side_effect = lambda delay, callback: callback()
        self.view = LiveView(self.app)

    def test_voice_routes_leave_pointer_color_intact(self):
        for phrase, mode in (("Jarvis, float this window", "mirror"), ("Magnify my cursor", "lens"),
                             ("freeze the lens", "freeze"), ("read the lens color", "color"),
                             ("resume the lens", "resume"), ("close the floating preview", "dismiss")):
            call = match_command(strip_address(phrase))
            self.assertEqual((call.name, call.arguments), ("live_view", {"mode": mode}))
        self.assertEqual(match_command("What color is this?").name, "pointer_colour")

    def test_aspect_ratio(self):
        self.assertEqual(fit(400, 300, 1920, 1080), (0, 37, 400, 262))
        self.assertEqual(fit(400, 300, 600, 900), (100, 0, 300, 300))

    def test_indirect_request_rejected(self):
        self.app.agent.request = "tell me about photography"
        with self.assertRaises(ValueError):
            self.view.request("lens")
        self.app.root.after.assert_not_called()

    def test_excluded_window_never_gets_thumbnail(self):
        self.app.agent.request = "float this window"
        self.app.agent.extras.memory.excluded.return_value = True
        with patch("jarvis.app.live_view.desktop.target_window", return_value={"title": "Private"}), \
                self.assertRaisesRegex(ValueError, "excluded"):
            self.view.request("mirror")
        self.assertIsNone(self.view.window)

    def test_frozen_lens_does_not_capture_again(self):
        self.view.mode = "lens"
        self.view.window = Mock()
        self.view.color = "#CAFED0"
        self.view.change("freeze")
        with patch.object(self.view, "_sample") as sample:
            self.assertEqual(self.view.change("color"), "#CAFED0")
            sample.assert_not_called()
        self.app.agent.stop.event.set()
        self.view._tick()
        self.assertIsNone(self.view.window)
        self.assertEqual(self.view.color, "")
