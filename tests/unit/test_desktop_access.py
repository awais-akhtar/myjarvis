"""Protected desktop boundaries fail before Windows input is sent."""
import unittest
from unittest.mock import patch

from jarvis.tools import desktop_access


class DesktopAccessTests(unittest.TestCase):
    def test_protected_desktop_requires_manual_handoff(self):
        with (patch.object(desktop_access, "interactive_desktop", return_value=False),
              self.assertRaisesRegex(RuntimeError, "protected desktop")):
            desktop_access.require_interactive_desktop()

    def test_interactive_desktop_allows_control(self):
        with patch.object(desktop_access, "interactive_desktop", return_value=True):
            self.assertIsNone(desktop_access.require_interactive_desktop())
