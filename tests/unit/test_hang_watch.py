"""A frozen window leaves a note saying where it was."""
import tempfile
import time
import unittest
from pathlib import Path
from unittest.mock import MagicMock

from jarvis.app.hang_watch import watch


class HangWatchTests(unittest.TestCase):
    def test_a_freeze_is_noted_once_with_its_place(self):
        with tempfile.TemporaryDirectory() as folder:
            log = Path(folder) / "hangs.log"
            stop = watch(MagicMock(), log, limit=0.1)  # the fake window never ticks again
            time.sleep(0.5)
            stop.set()
            text = log.read_text(encoding="utf-8")
            self.assertEqual(text.count("window unresponsive"), 1)
            self.assertIn("test_a_freeze_is_noted_once_with_its_place", text)


if __name__ == "__main__":
    unittest.main()
