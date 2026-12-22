import tempfile
import unittest
from pathlib import Path

from jarvis.agent.repair_commands import match_repair
from jarvis.tools.skills_repair import RepairSkills


class RepairToolTests(unittest.TestCase):
    def test_dns_and_explorer_report_what_happened(self):
        self.assertIn("Cleared", RepairSkills(flush=lambda: True).flush_dns()["say"])
        failed = RepairSkills(flush=lambda: False).flush_dns()
        self.assertFalse(failed["verified"])
        self.assertTrue(RepairSkills(explorer=lambda: True).restart_explorer()["verified"])
        stuck = RepairSkills(explorer=lambda: False).restart_explorer()
        self.assertFalse(stuck["verified"])
        self.assertIn("Run new task", stuck["say"])

    def test_startup_list_is_short_and_counted(self):
        tools = RepairSkills(startup=lambda: [(f"App{n}", "your account") for n in range(15)])
        said = tools.startup_apps()["say"]
        self.assertIn("15 programs", said)
        self.assertIn("and 3 more", said)
        self.assertIn("No programs", RepairSkills(startup=lambda: []).startup_apps()["say"])

    @staticmethod
    def name_of(pid):
        if pid != 11:
            raise OSError("gone")
        return "python.exe"

    def test_port_users_names_the_program_and_survives_a_vanished_one(self):
        tools = RepairSkills(connections=lambda: [(8080, "LISTEN", 11), (8080, "LISTEN", 12), (443, "ESTAB", 13)],
                             name_of=self.name_of)
        said = tools.port_users(8080)["say"]
        self.assertIn("python.exe (process 11)", said)
        self.assertIn("cannot read (process 12)", said)
        self.assertIn("Nothing is using port 9", tools.port_users(9)["say"])
        with self.assertRaises(ValueError):
            tools.port_users(70000)

    def test_file_hash_is_the_real_digest_and_missing_files_fail(self):
        with tempfile.TemporaryDirectory() as folder:
            path = Path(folder) / "a.txt"
            path.write_bytes(b"abc")
            tools = RepairSkills()
            self.assertIn("ba7816bf8f01cfea414140de5dae2223b00361a396177a9cb410ff61f20015ad",
                          tools.file_hash(str(path))["say"])
            self.assertIn("900150983cd24fb0d6963f7d28e17f72", tools.file_hash(str(path), "MD5")["say"])
            self.assertTrue(tools.file_hash(str(path) + "x")["verified"])  # an answer
            with self.assertRaises(ValueError):
                tools.file_hash(str(path), "crc")

    def test_read_aloud_uses_the_given_text_or_the_clipboard_and_never_nothing(self):
        spoken = []
        tools = RepairSkills(speak=spoken.append, clipboard=lambda: "copied words")
        tools.read_aloud("hello there")
        tools.read_aloud()
        self.assertEqual(spoken, ["hello there", "copied words"])
        self.assertFalse(RepairSkills(speak=spoken.append, clipboard=lambda: "").read_aloud()["verified"])
        self.assertFalse(RepairSkills(clipboard=lambda: "x").read_aloud()["verified"])


class InspectToolTests(unittest.TestCase):
    def test_service_status_and_restart_report_the_state_afterwards(self):
        states = iter([("Spooler", "Print Spooler", "stopped"), ("Spooler", "Print Spooler", "running")])
        calls = []
        tools = RepairSkills(service=lambda name: next(states), control=lambda a, n: (calls.append(a) or True, ""))
        self.assertIn("Restarted Print Spooler", tools.restart_service("spooler")["say"])
        self.assertEqual(calls, ["stop", "start"])
        self.assertIn("is running", RepairSkills(service=lambda n: ("S", "Print Spooler", "running")
                                                 ).service_status("print")["say"])
        self.assertTrue(RepairSkills(service=lambda n: None).service_status("nothing")["verified"])  # an answer

    def test_a_restart_that_needs_administrator_says_so_and_a_stuck_one_is_not_called_done(self):
        tools = RepairSkills(service=lambda n: ("S", "Print Spooler", "stopped"),
                             control=lambda a, n: (False, "Access is denied."))
        denied = tools.restart_service("spooler")
        self.assertFalse(denied["verified"])
        self.assertIn("administrator", denied["say"])
        tools = RepairSkills(service=lambda n: ("S", "Print Spooler", "stopped"), control=lambda a, n: (True, ""))
        self.assertFalse(tools.restart_service("spooler")["verified"])

    def test_recent_errors_are_short_and_bounded(self):
        asked = []
        lines = ["Mon 09:10|Disk|The device had a bad block " + "x" * 200,
                 "Mon 08:00|Service Control Manager|It failed"]
        tools = RepairSkills(events=lambda count: asked.append(count) or lines)
        said = tools.recent_errors(99)["say"]
        self.assertEqual(asked, [10])
        self.assertIn("2 recent errors", said)
        self.assertLess(len(said), 320)
        self.assertIn("no errors", RepairSkills(events=lambda c: []).recent_errors()["say"])

    def test_empty_folders_and_comparison_change_nothing(self):
        with tempfile.TemporaryDirectory() as base:
            root = Path(base)
            (root / "a/empty").mkdir(parents=True)
            (root / "a/full").mkdir()
            (root / "a/full/x.txt").write_text("1")
            (root / "b/full").mkdir(parents=True)
            (root / "b/full/x.txt").write_text("12")
            (root / "b/extra.txt").write_text("e")
            (root / "b/__pycache__").mkdir()
            (root / "b/__pycache__/x.pyc").write_text("noise")
            tools = RepairSkills()
            self.assertIn("1 empty folder in a: empty", tools.empty_folders(str(root / "a"))["say"])
            self.assertIn("no empty folders", tools.empty_folders(str(root / "b"))["say"])
            said = tools.compare_folders(str(root / "a"), str(root / "b"))["say"]
            self.assertIn("1 only in b (extra.txt)", said)
            self.assertIn("1 differ in size (full/x.txt)", said)
            self.assertTrue((root / "a/empty").exists())
            self.assertTrue(tools.compare_folders(str(root / "a"), str(root / "zz"))["verified"])  # an answer
            self.assertIn("same 1 files", tools.compare_folders(str(root / "a/full"), str(root / "a/full"))["say"])


class RepairPhraseTests(unittest.TestCase):
    def test_phrases(self):
        cases = {
            "flush the DNS cache": ("flush_dns", {}), "clear my dns": ("flush_dns", {}),
            "restart explorer": ("restart_explorer", {}), "my taskbar is frozen": ("restart_explorer", {}),
            "what programs start with windows": ("startup_apps", {}),
            "show me my startup programs": ("startup_apps", {}),
            "what is using port 8080": ("port_users", {"port": 8080}),
            "who's using port 3000": ("port_users", {"port": 3000}),
            "md5 checksum of C:/temp/a.zip": ("file_hash", {"path": "C:/temp/a.zip", "algorithm": "md5"}),
            "hash of the file report.pdf": ("file_hash", {"path": "report.pdf", "algorithm": "sha256"}),
            "is the print spooler service running": ("service_status", {"name": "print spooler"}),
            "restart the audio service": ("restart_service", {"name": "audio"}),
            "show me recent errors": ("recent_errors", {}), "why did my pc crash": ("recent_errors", {}),
            "find empty folders in D:/work": ("empty_folders", {"folder": "D:/work"}),
            "compare D:/a with D:/b": ("compare_folders", {"first": "D:/a", "second": "D:/b"}),
            "what is different between D:/a and D:/b": ("compare_folders", {"first": "D:/a", "second": "D:/b"}),
            "read this aloud": ("read_aloud", {"text": ""}), "read it out loud": ("read_aloud", {"text": ""}),
            "read out good morning everyone": ("read_aloud", {"text": "good morning everyone"}),
        }
        for said, (tool, arguments) in cases.items():
            call = match_repair(said)
            self.assertEqual((call.name, call.arguments) if call else None, (tool, arguments), said)

    def test_ordinary_orders_are_left_alone(self):
        for said in ("restart the computer", "open my downloads", "read the first line", "what is the weather",
                     "scroll down", "start the timer", "is it working", "restart my service plan"):
            self.assertIsNone(match_repair(said), said)


if __name__ == "__main__":
    unittest.main()
