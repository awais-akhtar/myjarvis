"""The "allow everything" tick skips permission boxes, but only once it has been confirmed."""
import unittest
from unittest.mock import MagicMock, patch

from jarvis.app.desktop_app import DesktopApp


class AllowEverythingTests(unittest.TestCase):
    def app(self):
        app = MagicMock()
        app.allow_everything = False
        app.set_routine = lambda: None
        return app

    def test_declining_the_warning_leaves_permissions_on(self):
        app = self.app()
        app.allow_all.get.return_value = True
        with patch("jarvis.app.desktop_app.messagebox.askyesno", return_value=False):
            DesktopApp.set_allow_all(app)
        self.assertFalse(app.allow_everything)
        app.allow_all.set.assert_called_with(False)

    def test_confirmed_tick_approves_without_a_box_except_for_the_cloud_model(self):
        app = self.app()
        app.allow_all.get.return_value = True
        with patch("jarvis.app.desktop_app.messagebox.askyesno", return_value=True):
            DesktopApp.set_allow_all(app)
        self.assertTrue(DesktopApp.request_approval(app, "open_app", {"app": "Chrome"}))
        self.assertTrue(DesktopApp.review_voice(app, "open chrome"))
        app.events.put.assert_called_once_with(("text", "Allowed automatically: open_app"))
        app.agent.stop.event.is_set.return_value = True
        self.assertFalse(DesktopApp.request_approval(app, "ask_larger_model", {}))


if __name__ == "__main__":
    unittest.main()
