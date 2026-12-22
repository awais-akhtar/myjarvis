"""Reading and switching the Windows power plan: asked for first, checked by reading it back, and undoable."""
import subprocess
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from jarvis.agent.device_commands import match_device
from jarvis.tools import machine, undo

SAVER, BALANCED = machine.POWER_PLANS["saver"], machine.POWER_PLANS["balanced"]


def done(code=0, out=""):
    return subprocess.CompletedProcess([], code, out, "")


class Windows:
    """A made-up powercfg: remembers the active plan and can be told to refuse."""

    def __init__(self, active=BALANCED, refuse=False):
        self.active, self.refuse, self.calls = active, refuse, []

    def __call__(self, argv, seconds=12, **_):
        self.calls.append(argv[1:])
        if argv[1] == "/setactive":
            if self.refuse:
                return done(1)
            self.active = argv[2]
            return done()
        return done(out=f"Power Scheme GUID: {self.active}  (whatever)")


class PowerPlanTests(unittest.TestCase):
    def run_with(self, windows, plan=""):
        with patch("jarvis.tools.child_process.run", windows):
            return machine.power_plan(plan)

    def test_the_plan_in_use_is_named_and_nothing_is_changed(self):
        windows = Windows(BALANCED)
        found = self.run_with(windows)
        self.assertEqual((found["plan"], found["verified"]), ("balanced", True))
        self.assertEqual([call[0] for call in windows.calls], ["/getactivescheme"])

    def test_a_switch_is_confirmed_by_reading_the_plan_back(self):
        found = self.run_with(Windows(BALANCED), "saver")
        self.assertTrue(found["verified"])
        self.assertIn("Switched to the saver", found["say"])

    def test_a_computer_that_refuses_the_plan_says_so_and_claims_nothing(self):
        found = self.run_with(Windows(BALANCED, refuse=True), "performance")
        self.assertFalse(found["verified"])
        self.assertIn("would not switch", found["say"])

    def test_an_unknown_plan_is_refused_before_anything_runs(self):
        windows = Windows()
        with self.assertRaises(ValueError):
            self.run_with(windows, "turbo")
        self.assertEqual(windows.calls, [])

    def test_a_vendor_plan_is_reported_as_custom(self):
        self.assertEqual(self.run_with(Windows("11111111-2222-3333-4444-555555555555"))["plan"], "custom")

    def test_switching_asks_first_and_reading_does_not(self):
        from jarvis.tools.registry import build
        with tempfile.TemporaryDirectory() as folder:
            tool = build(Path(folder))["power_plan"]
        self.assertTrue(tool.approval({"plan": "saver"}))
        self.assertFalse(tool.approval({}))

    def test_the_switch_can_be_undone_to_the_plan_before(self):
        windows = Windows(BALANCED)
        with patch("jarvis.tools.child_process.run", windows):
            before = undo._capture("power_plan", {"plan": "saver"})
            machine.power_plan("saver")
            step = undo._step("power_plan", {"plan": "saver"}, before, None)
            self.assertTrue(step.restore())
        self.assertEqual(windows.active, BALANCED)

    def test_only_a_switch_is_captured_for_undo(self):
        self.assertIs(undo._capture("power_plan", {}), undo.SKIP)


class PowerPlanPhraseTests(unittest.TestCase):
    def test_spoken_requests(self):
        for said, plan in (("switch to battery saver", "saver"), ("go to balanced", "balanced"),
                           ("switch to high performance", "performance"), ("set power plan to saver", "saver"),
                           ("what power plan am i on", "")):
            with self.subTest(said):
                call = match_device(said)
                self.assertEqual((call.name, call.arguments), ("power_plan", {"plan": plan}))


if __name__ == "__main__":
    unittest.main()
