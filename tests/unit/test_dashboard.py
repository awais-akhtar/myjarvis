"""Check dashboard navigation without starting an agent, tray or microphone."""
import sys
import tempfile
import unittest
from pathlib import Path
from unittest.mock import Mock


@unittest.skipUnless(sys.platform == "win32", "Windows desktop")
class DashboardTests(unittest.TestCase):
    def test_workspace_stages_commands_and_preserves_orb(self):
        import tkinter as tk

        from jarvis.app.dashboard import build
        from jarvis.app.voice_orb import VoiceOrb

        with tempfile.TemporaryDirectory() as folder:
            root = tk.Tk()
            self.addCleanup(root.destroy)
            root.withdraw()
            app = Mock(root=root, busy=False)
            app.settings.data_dir = Path(folder)
            app.settings.provider, app.settings.model = "qwen", "qwen3-vl-2b"
            app.agent.stop.paused.is_set.return_value = False
            for name in ("status", "turn_pause", "review", "speaking", "routine", "allow_all", "daily_briefing"):
                setattr(app, name, tk.StringVar(root))
            build(app, ["Natural"])

            def buttons(parent):
                for widget in parent.winfo_children():
                    if isinstance(widget, tk.Button):
                        yield widget
                    yield from buttons(widget)

            def click(title):
                next(button for button in buttons(root) if button["text"] == title).invoke()

            self.assertIsInstance(app.orb, VoiceOrb)
            for name in ("Voice", "Settings", "AI Core", "Workspace"):
                click(name)
            click("Excel")
            example = "Make a line chart from A1 to B8 titled Sales"
            click(example)
            self.assertEqual(app.entry.get(), example)
            app.submit.assert_not_called()
            app.record.assert_not_called()
            click("Command Center")
            click("Send")
            app.submit.assert_called_once()
