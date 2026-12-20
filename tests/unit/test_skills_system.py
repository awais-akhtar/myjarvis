import inspect
import os
import tempfile
import unittest
from collections import namedtuple
from pathlib import Path
from unittest.mock import patch

from jarvis.agent.system_commands import match_system
from jarvis.tools.skills_system import SystemSkills

Power = namedtuple("Power", "percent secsleft power_plugged")


class Fake:
    """Processes that only exist in this list; nothing real is ever touched."""

    def __init__(self, rows, windows=(), hung=(), stubborn=(), family=()):
        self.rows = {pid: (name, owner) for pid, name, owner in rows}
        self.windows, self._hung, self.stubborn = set(windows), set(hung), set(stubborn)
        self.family, self.asked, self.killed = set(family), set(), []

    def all(self):
        return [(pid, name, owner) for pid, (name, owner) in self.rows.items()]

    def own_family(self):
        return self.family

    def user(self):
        return "me"

    def windowed(self):
        return self.windows

    def hung(self):
        return self._hung

    def request_close(self, pids):
        self.asked |= pids
        for pid in pids - self.stubborn:
            self.rows.pop(pid, None)

    def wait(self, pids, seconds):
        return pids & set(self.rows)

    def kill(self, pid, name):
        self.killed.append(pid)
        self.rows.pop(pid)


class SystemSkillsTest(unittest.TestCase):
    def test_battery_disk_and_top(self):
        skills = SystemSkills(battery=lambda: Power(40, 3900, False),
                              disks=lambda: [("C:", 5 * 1024 ** 3, 100 * 1024 ** 3)],
                              processes=lambda: [("a.exe", 1024 ** 3, 5.0), ("a.exe", 1024 ** 3, 5.0),
                                                 ("b.exe", 10, 50.0)])
        assert "1 hour, 5 minutes left" in skills.battery_report()["say"]
        assert "nearly full" in skills.disk_report()["say"]
        assert skills.top_programs("memory")["say"].startswith("Most memory: a 2.0 GB")
        assert skills.top_programs("cpu")["say"].startswith("Most processor: b 50 percent")
        assert "no battery" in SystemSkills(battery=lambda: None).battery_report()["say"]
        assert "no time estimate" in SystemSkills(battery=lambda: Power(40, -1, False)).battery_report()["say"]

    def test_close_asks_first_and_forces_only_when_told(self):
        control = Fake([(10, "notepad.exe", "me")], windows=[10], stubborn=[10])
        skills = SystemSkills(control=control)
        assert skills.close_program("notepad")["verified"] is False
        assert control.asked == {10} and not control.killed
        assert skills.close_program("Notepad", force=True)["verified"] is True
        assert control.killed == [10]

    def test_close_never_touches_system_jarvis_or_other_users(self):
        control = Fake([(10, "explorer.exe", "me"), (11, "python.exe", "me"), (12, "app.exe", "SYSTEM"),
                        (13, "jarvis.exe", "me")], windows=[10, 11, 12, 13], family=[11])
        skills = SystemSkills(control=control)
        for name in ("explorer", "python", "app", "jarvis"):
            assert skills.close_program(name, force=True)["verified"] is False
        assert not control.asked and not control.killed

    def test_close_not_responding(self):
        control = Fake([(10, "a.exe", "me"), (11, "b.exe", "me")], windows=[10, 11], hung=[10, 11])
        assert "Say which one" in SystemSkills(control=control).close_program()["say"]
        control._hung = {11}
        assert SystemSkills(control=control).close_program()["say"] == "Closed b."
        assert control.asked == {11}

    def test_network_ping_uptime(self):
        reply = "Reply from 1.1.1.1: bytes=32 time=20ms TTL=57\nReply from 1.1.1.1: bytes=32 time<1ms TTL=57\n"
        skills = SystemSkills(addresses=lambda: [("Wi-Fi", "192.168.1.5")], wifi_name=lambda: "Home",
                              ping=lambda: reply,
                              boot_time=lambda: 0, clock=lambda: 90000, windows_version=lambda: "Windows 11")
        assert "Home" in skills.network_report()["say"] and "192.168.1.5" in skills.network_report()["say"]
        assert "about 10 milliseconds, 2 of 4 lost" in skills.ping_check()["say"]
        assert "1 day, 1 hour" in skills.uptime_report()["say"]
        assert "not connected" in SystemSkills(addresses=lambda: []).network_report()["say"]
        assert "No reply" in SystemSkills(ping=lambda: "Request timed out.").ping_check()["say"]

    def test_temp_cleanup_only_old_files_and_skips_in_use(self):
        with tempfile.TemporaryDirectory() as made:
            root = Path(made).resolve()
            folder = root / "Temp"
            (folder / "sub").mkdir(parents=True)
            old, busy = folder / "sub" / "old.log", folder / "busy.log"
            old.write_text("x" * 10)
            busy.write_text("y")
            later = old.stat().st_mtime + 3 * 24 * 3600
            new = folder / "new.log"
            new.write_text("z")
            os.utime(new, (later, later))
            real = os.remove

            def remove(path):
                # Nothing outside this test's own folder can be deleted, whatever the code does.
                assert Path(path).resolve().is_relative_to(root)
                if str(path).endswith("busy.log"):
                    raise PermissionError
                real(path)

            skills = SystemSkills(temp_dir=folder, clock=lambda: later)
            self.assertTrue(skills.temp_preview()["say"].startswith("2 temporary files"))
            self.assertTrue(old.exists())
            with patch.object(os, "remove", remove):
                result = skills.temp_clean()
            self.assertTrue(result["verified"])
            self.assertIn("Skipped 1", result["say"])
            self.assertFalse(old.exists())
            self.assertTrue(busy.exists() and new.exists())

    def test_temp_refuses_the_home_folder(self):
        with tempfile.TemporaryDirectory() as made:
            home = Path(made).resolve() / "Temp"
            home.mkdir()
            with patch.object(Path, "home", lambda: home):
                # temp_preview shares the folder check with temp_clean and cannot delete.
                self.assertFalse(SystemSkills(temp_dir=home).temp_preview()["verified"])
                self.assertFalse(SystemSkills(temp_dir=home.parent).temp_preview()["verified"])

    def test_tools_contract(self):
        tools = SystemSkills().tools()
        for name, tool in tools.items():
            self.assertEqual(set(inspect.signature(tool.function).parameters), set(tool.fields), name)
        self.assertEqual({n for n, t in tools.items() if t.approval}, SystemSkills.ACTIONS)

    def test_phrases(self):
        for text, name, arguments in (
            ("battery report", "battery_report", {}),
            ("how full are my drives", "disk_report", {}),
            ("what is slowing my computer?", "top_programs", {}),
            ("what's using my memory", "top_programs", {"by": "memory"}),
            ("force close chrome", "close_program", {"name": "chrome", "force": True}),
            ("close the program notepad", "close_program", {"name": "notepad", "force": False}),
            ("close the not responding program", "close_program", {"name": "", "force": False}),
            ("network report", "network_report", {}),
            ("ping test", "ping_check", {}),
            ("when did my computer last boot", "uptime_report", {}),
            ("clean up temp files", "temp_preview", {}),
            ("delete the temp files", "temp_clean", {}),
        ):
            call = match_system(text)
            self.assertEqual((call.name, call.arguments), (name, arguments), text)

    def test_leaves_other_commands(self):
        for text in ["close notepad", "close window", "kill it", "close the tab", "end task",
                     "what is my ip", "delete the file notes.txt"]:
            self.assertIsNone(match_system(text), text)


if __name__ == "__main__":
    unittest.main()
