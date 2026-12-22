"""Slow Windows programs must not hold a request: stopping or running out of time ends them at once."""
import subprocess
import sys
import time
import unittest

from jarvis.tools import child_process
from jarvis.tools.skills_machine import MachineSkills

SLEEP = [sys.executable, "-c", "import time; time.sleep(30)"]
HELLO = [sys.executable, "-c", "print('hello')"]


class ChildProcessTests(unittest.TestCase):
    def tearDown(self):
        child_process.cancelled = lambda: False

    def test_a_quick_program_returns_its_output(self):
        done = child_process.run(HELLO, 10)
        self.assertEqual((done.returncode, done.stdout.strip()), (0, "hello"))

    def test_a_program_that_runs_out_of_time_is_ended_promptly(self):
        started = time.monotonic()
        with self.assertRaises(subprocess.TimeoutExpired):
            child_process.run(SLEEP, 0.5)
        self.assertLess(time.monotonic() - started, 5)

    def test_saying_stop_ends_the_program_at_once(self):
        child_process.cancelled = lambda: True
        started = time.monotonic()
        with self.assertRaises(child_process.Cancelled):
            child_process.run(SLEEP, 25)
        self.assertLess(time.monotonic() - started, 5)

    def test_a_stopped_lookup_reads_as_nothing_found_not_a_crash(self):
        def stopped(script):
            raise child_process.Cancelled("stopped")
        self.assertFalse(MachineSkills(shell=stopped).gpu_info()["verified"])

    def test_the_machine_pack_no_longer_waits_twenty_five_seconds(self):
        import inspect

        from jarvis.tools.child_process import powershell
        self.assertLessEqual(inspect.signature(powershell).parameters["seconds"].default, 15)


if __name__ == "__main__":
    unittest.main()
