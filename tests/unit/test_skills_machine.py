"""Read-only facts about the computer and its files. Shell-based tools run only against a fake shell."""

import os
import re
import subprocess
import tempfile
import threading
import time
import unittest
from pathlib import Path
from unittest import mock

from jarvis.tools.skills_machine import (
    COUNT_LIMIT,
    CSV_ROWS,
    PRIVATE_VAR,
    TREE_LIMIT,
    MachineSkills,
    _is_private_file,
    _size,
)

ODD_VALUES = (
    "",
    " ",
    "-1",
    "0",
    "1e999",
    "nan",
    "inf",
    "9" * 400,
    "\ud83d",
    "\U0001f600",
    "x" * 5000,
    "../" * 200,
    "\x00",
    "None",
    "C:\\",
    "CON",
    "NUL",
)

SECRET_FILES = (
    ".env",
    "prod.env",
    ".env.local",
    "id_rsa",
    "id_dsa",
    "id_ecdsa",
    "id_ed25519",
    "server.pem",
    "x.key",
    "cert.pfx",
    "cert.p12",
    "vault.kdbx",
    "putty.ppk",
    "api_keys.txt",
    "apikey.txt",
    "api-key.txt",
    "keys.txt",
    "token.json",
    "tokens.txt",
    "auth.json",
    "login.txt",
    "logins.json",
    "Login Data",
    "private.txt",
    "wallet.dat",
    "passwd",
    "shadow",
    "secrets.yaml",
    "credentials.json",
    "my passwords.csv",
    "key4.db",
    "bank-details.txt",
    "recovery-codes.txt",
    "2fa-backup.txt",
    "seed-phrase.txt",
    "mnemonic.txt",
    ".bash_history",
    "NTUSER.DAT",
    "web.config",
    "appsettings.json",
    "appsettings.Production.json",
    "terraform.tfstate",
    "kubeconfig",
    ".npmrc",
    ".pypirc",
    ".netrc",
    "cookies.sqlite",
)
HARMLESS_FILES = (
    "secretary.docx",
    "notes.environment",
    "report.txt",
    "readme.md",
    "data.csv",
    "monkey.txt",
    "hotkeys.txt",
    "turkey.txt",
    "authority.doc",
    "shadowplay.txt",
    "budget 2026.csv",
    "photo.png",
    "keyboard.txt",
    "environment.md",
)


def fake(output="", error=None):
    calls = []

    def shell(script, seconds=25):
        calls.append(script)
        if error:
            raise error
        return output

    shell.calls = calls
    return shell


def run_with_timeout(function, seconds=20.0):
    box = {}

    def work():
        try:
            box["value"] = function()
        except BaseException as error:  # noqa: BLE001 - re-raised below
            box["error"] = error

    thread = threading.Thread(target=work, daemon=True)
    thread.start()
    thread.join(seconds)
    if thread.is_alive():
        raise AssertionError("call did not finish in time")
    if "error" in box:
        raise box["error"]
    return box["value"]


class MachineCase(unittest.TestCase):
    def setUp(self):
        self.folder = Path(tempfile.mkdtemp())
        self.addCleanup(self._clean)

    def _clean(self):
        import shutil

        shutil.rmtree(self.folder, ignore_errors=True)

    def tools(self, shell=None):
        return MachineSkills(shell=shell or fake()).tools()

    def run_tool(self, name, *args, shell=None, **kwargs):
        reply = self.tools(shell)[name].function(*args, **kwargs)
        self.assertIsInstance(reply["say"], str)
        self.assertIsInstance(reply["verified"], bool)
        return reply

    def say(self, name, *args, **kwargs):
        reply = self.run_tool(name, *args, **kwargs)
        self.assertTrue(reply["verified"], reply["say"])
        return reply["say"]

    def nothing(self, name, /, *args, **kwargs):
        """A lookup that found nothing: an honest answer, not a failure, so a chain of orders goes on."""
        reply = self.run_tool(name, *args, **kwargs)
        self.assertTrue(reply["verified"], reply["say"])
        return reply["say"]

    def refused(self, name, *args, **kwargs):
        reply = self.run_tool(name, *args, **kwargs)
        self.assertFalse(reply["verified"], reply["say"])
        return reply["say"]

    def write(self, name, data="hello\n"):
        path = self.folder / name
        path.parent.mkdir(parents=True, exist_ok=True)
        if isinstance(data, bytes):
            path.write_bytes(data)
        else:
            path.write_text(data, encoding="utf-8")
        return path


class RealProbeTests(MachineCase):
    """The only tools that touch the real machine: they read, and they cannot change anything."""

    def test_cpu_info(self):
        said = self.say("cpu_info")
        self.assertRegex(said, r"\d+ cores?, \d+ threads?")
        self.assertRegex(said, r"\d+ percent busy now\.$")

    def test_memory_info_matches_the_system(self):
        import psutil

        said = self.say("memory_info")
        match = re.fullmatch(
            r"Memory: ([\d.]+) (\w+) total, ([\d.]+) (\w+) free, (\d+) percent used\. Page file: .+ of .+ used\.", said
        )
        self.assertIsNotNone(match, said)
        factor = {"bytes": 1, "KB": 1024, "MB": 1024**2, "GB": 1024**3, "TB": 1024**4}
        total = float(match[1]) * factor[match[2]]
        self.assertAlmostEqual(total / psutil.virtual_memory().total, 1, delta=0.01)
        self.assertLessEqual(float(match[3]) * factor[match[4]], total * 1.01)
        self.assertLessEqual(abs(int(match[5]) - psutil.virtual_memory().percent), 15)

    def test_size_text(self):
        for count, expected in (
            (0, "0 bytes"),
            (1, "1 bytes"),
            (1023, "1,023 bytes"),
            (1024, "1 KB"),
            (1536, "1.5 KB"),
            (1024**2, "1 MB"),
            (1024**3 * 8, "8 GB"),
            (1024**4, "1 TB"),
            (1024**5 * 2, "2,048 TB"),
        ):
            self.assertEqual(_size(count), expected, count)


class FakeShellTests(MachineCase):
    def test_gpu(self):
        shell = fake("NVIDIA GeForce RTX 3060|31.0.15.3623\nIntel(R) UHD Graphics|30.0.101.1\n")
        self.assertEqual(
            self.say("gpu_info", shell=shell),
            "Graphics: NVIDIA GeForce RTX 3060 (driver 31.0.15.3623); Intel(R) UHD Graphics (driver 30.0.101.1).",
        )
        self.assertIn("Win32_VideoController", shell.calls[0])
        self.assertEqual(self.say("gpu_info", shell=fake("Basic Display|")), "Graphics: Basic Display (driver ).")
        self.assertEqual(self.say("gpu_info", shell=fake("NoPipes")), "Graphics: NoPipes (driver NoPipes).")

    def test_printers(self):
        shell = fake("Brother HL|True\nPDF Writer|False\nFax|False\n")
        self.assertEqual(self.say("list_printers", shell=shell), "3 printers: Brother HL (default), PDF Writer, Fax.")
        self.assertEqual(self.say("list_printers", shell=fake("Only|True")), "1 printer: Only (default).")
        self.assertEqual(self.say("list_printers", shell=fake("")), "No printers are installed.")
        many = "\n".join(f"P{n}|False" for n in range(30))
        said = self.say("list_printers", shell=fake(many))
        self.assertTrue(said.startswith("30 printers: P0, P1"), said)
        self.assertNotIn("P9,", said)  # only the first eight are read out

    def test_windows_updates(self):
        shell = fake("KB5034441|10 Jan 2024\nKB5034123|9 Jan 2024")
        self.assertEqual(
            self.say("windows_updates", shell=shell),
            "Latest updates: KB5034441 on 10 Jan 2024; KB5034123 on 9 Jan 2024.",
        )
        self.assertIn("could not read the update history", self.refused("windows_updates", shell=fake("")))

    def test_scheduled_tasks(self):
        self.assertEqual(
            self.say("scheduled_tasks", shell=fake("Backup\nSync")),
            "2 scheduled tasks from other programs: Backup, Sync.",
        )
        self.assertEqual(
            self.say("scheduled_tasks", shell=fake("Backup")), "1 scheduled task from other programs: Backup."
        )
        self.assertIn("No scheduled tasks", self.say("scheduled_tasks", shell=fake("  \n \n")))
        many = "\n".join(f"Task{n}" for n in range(12))
        said = self.say("scheduled_tasks", shell=fake(many))
        self.assertTrue(said.endswith("Task7, and 4 more."), said)
        self.assertTrue(said.startswith("12 scheduled tasks"), said)

    def test_usb_devices(self):
        self.assertEqual(
            self.say("usb_devices", shell=fake("Mouse\nKeyboard\nMouse\nHub")), "3 USB entries: Mouse, Keyboard, Hub."
        )
        self.assertEqual(self.say("usb_devices", shell=fake("Mouse")), "1 USB entry: Mouse.")
        self.assertEqual(self.say("usb_devices", shell=fake("")), "I see no USB devices.")

    def test_a_missing_or_stuck_shell_is_the_same_as_nothing_found(self):
        for error in (
            FileNotFoundError("no powershell"),
            OSError("blocked"),
            subprocess.TimeoutExpired("powershell", 25),
            subprocess.CalledProcessError(1, "powershell"),
            PermissionError("no"),
        ):
            for name in ("gpu_info", "list_printers", "windows_updates", "scheduled_tasks", "usb_devices"):
                reply = self.run_tool(name, shell=fake(error=error))
                self.assertTrue(reply["say"], name)
                self.assertNotIn("Traceback", reply["say"])

    def test_odd_shell_output_is_handled(self):
        for output in (None, 5, b"bytes", "\ud83d|\ud83d", "|" * 5000, "x" * 100_000, "\n" * 1000, "a|b|c|d"):
            for name in ("gpu_info", "list_printers", "windows_updates", "scheduled_tasks", "usb_devices"):
                reply = self.run_tool(name, shell=fake(output))
                self.assertLessEqual(len(reply["say"]), 330, name)

    def test_the_shell_is_given_only_read_commands(self):
        shell = fake("x|y")
        for name in ("gpu_info", "list_printers", "windows_updates", "scheduled_tasks", "usb_devices"):
            self.run_tool(name, shell=shell)
        self.assertEqual(len(shell.calls), 5)
        for script in shell.calls:
            self.assertRegex(script, r"^\(?Get-")
            for verb in ("Remove-", "Set-", "Stop-", "Start-", "Restart-", "New-", "Invoke-", "Disable-", "Enable-"):
                self.assertNotIn(verb, script)


class EnvVariableTests(MachineCase):
    def env(self, name, value):
        return mock.patch.dict(os.environ, {name: value})

    def test_a_plain_variable_is_read(self):
        with self.env("JARVIS_TEST_COLOUR", "blue"):
            self.assertEqual(self.say("env_variable", "JARVIS_TEST_COLOUR"), "JARVIS_TEST_COLOUR is blue.")
            self.assertEqual(self.say("env_variable", "  JARVIS_TEST_COLOUR  "), "JARVIS_TEST_COLOUR is blue.")

    def test_not_set_and_empty(self):
        self.assertEqual(self.nothing("env_variable", "JARVIS_NOT_SET_ANYWHERE"), "JARVIS_NOT_SET_ANYWHERE is not set.")
        self.assertEqual(self.refused("env_variable", ""), "Tell me which environment variable.")
        self.assertEqual(self.refused("env_variable", "   "), "Tell me which environment variable.")

    def test_secret_names_are_never_read(self):
        for name in (
            "MY_API_KEY",
            "GITHUB_TOKEN",
            "DB_PASSWORD",
            "AWS_SECRET_ACCESS_KEY",
            "SESSION_ID",
            "COOKIE_JAR",
            "OAUTH_AUTH",
            "PRIVATE_THING",
            "CREDENTIAL_FILE",
            "DATABASE_URL",
            "MONGO_URI",
            "SENTRY_DSN",
            "GH_PAT",
            "REDIS_CONN",
            "BEARER_VALUE",
            "JWT_SIGNING",
            "PASSWORD_SALT",
            "REQUEST_SIGNATURE",
            "DB_CONNECTION",
            "SMTP_PWD",
            "MYURL",
        ):
            with self.env(name, "visible-value-123"):
                said = self.say("env_variable", name)
                self.assertIn("will not read it out", said, name)
                self.assertNotIn("visible-value-123", said, name)
                self.assertRegex(PRIVATE_VAR.pattern, "url")

    def test_common_harmless_names_are_not_caught_by_the_new_short_words(self):
        for name in (
            "PATH",
            "PATHEXT",
            "TEMP",
            "USERPROFILE",
            "COMPUTERNAME",
            "OS",
            "HOMEDRIVE",
            "NUMBER_OF_PROCESSORS",
        ):
            self.assertIsNone(PRIVATE_VAR.search(name), name)

    def test_secret_looking_values_are_never_read_whatever_the_name(self):
        for value in (
            "postgres://admin:hunter2@db.example.com/prod",
            "https://user:pa55@host/x",
            "sk-abcdefgh12345678",
            "AKIAIOSFODNN7EXAMPLE",
            "Bearer abcdefghij1234567",
            "4111111111111111",
            "Aa1Bb2Cc3Dd4Ee5Ff6Gg7",
        ):
            with self.env("JARVIS_HARMLESS_NAME", value):
                said = self.say("env_variable", "JARVIS_HARMLESS_NAME")
                self.assertIn("looks like a secret", said, value)
                self.assertNotIn(value, said)
                self.assertNotIn("hunter2", said)

    def test_ordinary_values_are_read_and_long_ones_cut(self):
        with self.env("JARVIS_LANG", "en_GB"):
            self.assertEqual(self.say("env_variable", "JARVIS_LANG"), "JARVIS_LANG is en_GB.")
        with self.env("JARVIS_ADDR", "https://example.com/page"):
            self.assertEqual(self.say("env_variable", "JARVIS_ADDR"), "JARVIS_ADDR is https://example.com/page.")
        with self.env("JARVIS_LONG", "word " * 2000):
            self.assertLessEqual(len(self.say("env_variable", "JARVIS_LONG")), 330)
        with self.env("JARVIS_EMPTY", ""):
            self.assertEqual(self.say("env_variable", "JARVIS_EMPTY"), "JARVIS_EMPTY is .")


class FolderTreeTests(MachineCase):
    def test_outline_sorted_with_folders_first_and_depth(self):
        self.write("b.txt")
        self.write("A.txt")
        self.write("sub/inner.txt")
        self.write("sub/deep/deeper.txt")
        (self.folder / "zdir").mkdir()
        say = self.say("folder_tree", str(self.folder))
        self.assertEqual(say, f"{self.folder.name}: sub/, deep/, inner.txt, zdir/, A.txt, b.txt.")
        shallow = self.say("folder_tree", str(self.folder), "1")
        self.assertEqual(shallow, f"{self.folder.name}: sub/, zdir/, A.txt, b.txt.")
        deep = self.say("folder_tree", str(self.folder), "4")
        self.assertIn("deeper.txt", deep)
        self.assertNotIn("deeper.txt", self.say("folder_tree", str(self.folder), "2"))

    def test_noise_folders_are_skipped(self):
        for noisy in ("__pycache__", ".git", "node_modules", ".venv"):
            self.write(f"{noisy}/x.txt")
        self.write("real.txt")
        say = self.say("folder_tree", str(self.folder))
        self.assertEqual(say, f"{self.folder.name}: real.txt.")

    def test_depth_is_clamped_and_forgiving(self):
        self.write("a/b/c/d/e/f.txt")
        for depth in ("0", "-5", "abc!", "", None, "1e9", "inf", "9" * 400):
            try:
                said = self.run_tool("folder_tree", str(self.folder), depth)["say"]
            except ValueError:
                continue
            self.assertNotIn("f.txt", said, depth)  # never deeper than four levels
        self.assertIn("d/", self.say("folder_tree", str(self.folder), "99"))
        self.assertEqual(
            self.say("folder_tree", str(self.folder), "99"), self.say("folder_tree", str(self.folder), "4")
        )

    def test_big_folders_stop_with_and_more(self):
        for n in range(TREE_LIMIT + 20):
            self.write(f"file{n:03d}.txt")
        said = self.say("folder_tree", str(self.folder))
        self.assertLessEqual(len(said), 330)  # the spoken answer is cut, never the whole tree read out
        self.assertNotIn("file040", said)

    def test_long_names_are_cut(self):
        self.write("n" * 200 + ".txt")
        said = self.say("folder_tree", str(self.folder))
        self.assertIn("...", said)
        self.assertLessEqual(len(said), 330)

    def test_bad_folders(self):
        self.assertEqual(self.refused("folder_tree", ""), "Tell me which folder.")
        self.assertEqual(self.refused("folder_tree", "   "), "Tell me which folder.")
        self.assertIn("could not find a folder", self.nothing("folder_tree", str(self.folder / "missing")))
        file = self.write("f.txt")
        self.assertIn("could not find a folder", self.nothing("folder_tree", str(file)))
        empty = self.folder / "empty"
        empty.mkdir()
        self.assertEqual(self.say("folder_tree", str(empty)), "empty: .")

    def test_symbolic_links_are_not_followed(self):
        target = self.folder / "target"
        (target / "inside").mkdir(parents=True)
        (target / "inside" / "x.txt").write_text("x")
        link = self.folder / "link"
        try:
            os.symlink(target, link, target_is_directory=True)
        except (OSError, NotImplementedError):
            self.skipTest("this account may not create symbolic links")
        said = self.say("folder_tree", str(self.folder), "4")
        self.assertNotIn("link", said)


class FilePreviewTests(MachineCase):
    def test_first_lines(self):
        path = self.write("a.txt", "one\ntwo\n\nfour\nfive\n")
        self.assertEqual(self.say("file_preview", str(path)), "a.txt, first 5 lines: one | two |  | four | five")
        self.assertEqual(self.say("file_preview", str(path), "2"), "a.txt, first 2 lines: one | two")
        self.assertEqual(self.say("file_preview", str(path), "1"), "a.txt, first 1 line: one")
        self.assertEqual(self.say("file_preview", str(path), "0"), "a.txt, first 1 line: one")
        self.assertEqual(self.say("file_preview", str(path), "999"), "a.txt, first 5 lines: one | two |  | four | five")

    def test_empty_file(self):
        path = self.write("empty.txt", "")
        self.assertEqual(self.say("file_preview", str(path)), "empty.txt, first 0 lines: ")

    def test_unicode_and_odd_encodings(self):
        path = self.write("u.txt", "caf\u00e9 \U0001f600\n")
        self.assertIn("caf\u00e9 \U0001f600", self.say("file_preview", str(path)))
        latin = self.write("l.txt", b"caf\xe9\nok\n")
        self.assertIn("ok", self.say("file_preview", str(latin)))  # bad bytes are replaced, not fatal
        bom = self.write("b.txt", b"\xef\xbb\xbfhello\n")
        self.assertIn("hello", self.say("file_preview", str(bom)))

    def test_binary_files_are_refused(self):
        path = self.write("blob.dat", b"MZ\x00\x01\x02binary")
        self.assertEqual(self.refused("file_preview", str(path)), "That looks like a binary file, not text.")

    def test_a_giant_single_line_is_cut(self):
        path = self.write("long.txt", "x" * 5_000_000 + "\nsecond\n")
        said = self.say("file_preview", str(path))
        self.assertLessEqual(len(said), 330)
        self.assertIn("...", said)
        many = self.write("many.txt", "".join(f"{'y' * 200}\n" for _ in range(40)))
        self.assertLessEqual(len(self.say("file_preview", str(many), "30")), 330)

    def test_missing_empty_and_folder_paths(self):
        self.assertIn("could not find a file", self.nothing("file_preview", str(self.folder / "missing.txt")))
        self.assertIn("could not find a file", self.nothing("file_preview", str(self.folder)))
        self.assertIn("could not find a file", self.nothing("file_preview", ""))
        self.assertIn("could not find a file", self.nothing("file_preview", "   "))

    def test_an_unreadable_file_is_refused_politely(self):
        path = self.write("locked.txt")
        with mock.patch.object(Path, "open", side_effect=PermissionError("denied")):
            self.assertEqual(self.refused("file_preview", str(path)), "I could not open locked.txt.")

    def test_lines_argument_odd_values(self):
        path = self.write("a.txt", "one\n")
        for value in ("-1", "1e999", "inf", "9" * 400, "", None, "\ud83d"):
            try:
                said = self.run_tool("file_preview", str(path), value)["say"]
            except ValueError:
                continue
            self.assertIn("one", said, value)

    def test_every_secret_looking_name_is_refused_and_its_content_never_read(self):
        for name in SECRET_FILES:
            path = self.write(f"secretdir/{name}", "SUPERSECRETCONTENT=1\n")
            said = self.refused("file_preview", str(path))
            self.assertIn("holds secrets", said, name)
            self.assertNotIn("SUPERSECRETCONTENT", said, name)

    def test_harmless_names_are_read(self):
        for name in HARMLESS_FILES:
            path = self.write(f"plain/{name}", "just text\n")
            self.assertIn("just text", self.say("file_preview", str(path)), name)

    def test_a_link_with_an_innocent_name_to_a_secret_file_is_refused(self):
        secret = self.write("id_rsa", "PRIVATEKEYDATA\n")
        link = self.folder / "holiday.txt"
        try:
            os.symlink(secret, link)
        except (OSError, NotImplementedError):
            self.skipTest("this account may not create symbolic links")
        self.assertIn("holds secrets", self.refused("file_preview", str(link)))
        self.assertIn("could not use a file", self.refused("csv_summary", str(link)))

    def test_the_name_check_itself(self):
        for name in SECRET_FILES:
            self.assertTrue(_is_private_file(Path(name)), name)
        for name in HARMLESS_FILES:
            self.assertFalse(_is_private_file(Path(name)), name)
        self.assertTrue(_is_private_file(Path("C:/Users/me/.ssh/id_rsa")))
        self.assertTrue(_is_private_file(Path("C:/Users/me/.ssh/notes.txt")))  # all of a key folder is private
        self.assertFalse(_is_private_file(Path("")))


class CsvSummaryTests(MachineCase):
    def test_summary_with_numbers(self):
        path = self.write("sales.csv", "item,qty,price\napple,2,1.50\npear,4,2.50\nfig,6,3.50\n")
        self.assertEqual(
            self.say("csv_summary", str(path)),
            "sales.csv: 3 rows, 3 columns (item, qty, price). "
            "Numbers: qty 2 to 6, average 4; price 1.5 to 3.5, average 2.5.",
        )

    def test_thousands_separators_and_quotes(self):
        path = self.write("m.csv", 'name,amount\n"Smith, J","1,200"\n"Lee","3,400"\n')
        self.assertEqual(
            self.say("csv_summary", str(path)),
            "m.csv: 2 rows, 2 columns (name, amount). Numbers: amount 1,200 to 3,400, average 2,300.",
        )

    def test_no_number_columns_and_one_row(self):
        path = self.write("w.csv", "a,b\nx,y\n")
        self.assertEqual(self.say("csv_summary", str(path)), "w.csv: 1 row, 2 columns (a, b). No number columns.")
        header = self.write("h.csv", "only,header\n")
        self.assertEqual(
            self.say("csv_summary", str(header)), "h.csv: 0 rows, 2 columns (only, header). No number columns."
        )

    def test_empty_and_binary_files(self):
        self.assertEqual(self.refused("csv_summary", str(self.write("e.csv", ""))), "That file is empty.")
        self.assertIn("binary", self.refused("csv_summary", str(self.write("b.csv", b"\x00\x01\x02,\x00\n1,2\n"))))
        self.assertIn("binary", self.refused("csv_summary", str(self.write("junk.csv", b"\xff\xfe\x00\x00" * 10))))

    def test_semicolon_tab_and_pipe_files(self):
        semi = self.write("de.csv", "name;score;city\nAnna;10;Berlin\nBen;20;Bonn\n")
        self.assertEqual(
            self.say("csv_summary", str(semi)),
            "de.csv: 2 rows, 3 columns (name, score, city). Numbers: score 10 to 20, average 15.",
        )
        tab = self.write("t.tsv", "a\tb\n1\t2\n3\t4\n")
        self.assertIn("2 columns (a, b)", self.say("csv_summary", str(tab)))
        pipe = self.write("p.csv", "a|b|c\n1|2|3\n")
        self.assertIn("3 columns (a, b, c)", self.say("csv_summary", str(pipe)))
        comma = self.write("c.csv", 'a,b\n"x;y;z",2\n"p;q",3\n')
        self.assertIn("2 columns (a, b)", self.say("csv_summary", str(comma)))

    def test_huge_headers_are_cut(self):
        path = self.write(
            "wide.csv", ",".join(f"{'c' * 500}{n}" for n in range(40)) + "\n" + ",".join("1" for _ in range(40)) + "\n"
        )
        said = self.say("csv_summary", str(path))
        self.assertLessEqual(len(said), 330)
        self.assertIn("40 columns", said)
        self.assertIn("...", said)

    def test_a_huge_cell_and_odd_numbers(self):
        path = self.write("odd.csv", "a,b\n" + "9" * 400 + ",nan\ninf,1e999\n1,2\n3,4\n")
        said = self.say("csv_summary", str(path))
        self.assertNotIn("inf", said.replace("columns", ""))
        self.assertNotIn("nan", said)
        field = self.write("big.csv", "a\n" + "x" * 500_000 + "\n")
        self.assertLessEqual(len(self.run_tool("csv_summary", str(field))["say"]), 330)

    def test_many_rows_are_counted_and_the_limit_is_said(self):
        path = self.write("many.csv", "n\n" + "1\n" * 1000)
        self.assertIn("1000 rows", self.say("csv_summary", str(path)))
        with mock.patch("jarvis.tools.skills_machine.CSV_ROWS", 50):
            said = self.say("csv_summary", str(path))
        self.assertIn("50+ rows", said)
        self.assertNotIn("1000 rows", said)
        self.assertGreaterEqual(CSV_ROWS, 100_000)

    def test_missing_secret_and_empty_paths(self):
        self.assertIn("could not use a file", self.refused("csv_summary", str(self.folder / "missing.csv")))
        self.assertIn("could not use a file", self.refused("csv_summary", ""))
        self.assertIn("could not use a file", self.refused("csv_summary", str(self.folder)))
        for name in SECRET_FILES:
            path = self.write(f"s/{name}", "a,b\n1,2\n")
            self.assertIn("could not use a file", self.refused("csv_summary", str(path)), name)
        for name in ("secretary.csv", "notes.environment"):
            path = self.write(f"s/{name}", "a,b\n1,2\n")
            self.assertIn("1 row", self.say("csv_summary", str(path)), name)

    def test_a_long_path_in_the_refusal_is_cut(self):
        said = self.refused("csv_summary", "x" * 5000)
        self.assertLessEqual(len(said), 330)


class CountByTypeTests(MachineCase):
    def test_counts_by_extension(self):
        for name in ("a.txt", "b.TXT", "c.py", "d", "sub/e.txt", "sub/f.md"):
            self.write(name)
        said = self.say("count_by_type", str(self.folder))
        self.assertTrue(said.startswith(f"6 files in {self.folder.name}: 3 .txt, "), said)
        for part in ("1 .py", "1 no extension", "1 .md"):
            self.assertIn(part, said)

    def test_one_file_and_no_files(self):
        self.write("only.txt")
        self.assertEqual(self.say("count_by_type", str(self.folder)), f"1 file in {self.folder.name}: 1 .txt.")
        empty = self.folder / "nothing"
        empty.mkdir()
        self.assertEqual(self.say("count_by_type", str(empty)), "nothing has no files.")

    def test_noise_folders_are_not_counted(self):
        self.write("node_modules/x.js")
        self.write(".git/config")
        self.write("keep.txt")
        self.assertEqual(self.say("count_by_type", str(self.folder)), f"1 file in {self.folder.name}: 1 .txt.")

    def test_bad_folders(self):
        self.assertEqual(self.refused("count_by_type", ""), "Tell me which folder.")
        self.assertIn("could not find a folder", self.nothing("count_by_type", str(self.folder / "missing")))
        self.assertIn("could not find a folder", self.nothing("count_by_type", str(self.write("f.txt"))))

    def test_it_says_when_it_stopped_at_the_file_limit(self):
        for n in range(30):
            self.write(f"d{n // 10}/f{n}.txt")
        with mock.patch("jarvis.tools.skills_machine.COUNT_LIMIT", 12):
            said = self.say("count_by_type", str(self.folder))
        self.assertTrue(said.startswith("At least "), said)
        self.assertIn("stopped counting", said)
        self.assertGreaterEqual(COUNT_LIMIT, 10_000)

    def test_the_number_of_folders_visited_is_bounded(self):
        for n in range(30):
            (self.folder / f"d{n}").mkdir()
        with mock.patch("jarvis.tools.skills_machine.FOLDER_LIMIT", 5):
            said = self.say("count_by_type", str(self.folder))
        self.assertIn("stopped counting", said)
        self.write("d1/x.txt")
        with mock.patch("jarvis.tools.skills_machine.FOLDER_LIMIT", 1):
            self.assertIn("stopped counting", self.say("count_by_type", str(self.folder)))

    def test_scan_deadline_never_reports_a_partial_tree_as_empty(self):
        self.write("inside/notes.txt")
        with mock.patch("jarvis.tools.skills_machine.COUNT_SECONDS", 0):
            result = self.say("count_by_type", str(self.folder))
        self.assertIn("stopped counting", result)
        self.assertNotIn("has no files", result)

    def test_long_extensions_and_names_are_cut(self):
        self.write("x." + "e" * 200)
        said = self.say("count_by_type", str(self.folder))
        self.assertLessEqual(len(said), 330)


class OddInputTests(MachineCase):
    def test_every_tool_survives_odd_values(self):
        tools = self.tools(fake("a|b\nc|d"))
        started = time.monotonic()
        for name, tool in tools.items():
            if name in ("cpu_info", "memory_info"):
                continue
            for value in ODD_VALUES:
                for fields in (tool.fields, tool.required):
                    kwargs = {field: value for field in fields}
                    try:
                        reply = run_with_timeout(lambda tool=tool, kwargs=kwargs: tool.function(**kwargs))
                    except ValueError:
                        continue
                    except AssertionError:
                        self.fail(f"{name} hung on {value[:20]!r}")
                    except Exception as error:  # noqa: BLE001
                        self.fail(f"{name}({value[:20]!r}) raised {type(error).__name__}: {error}")
                    self.assertIsInstance(reply["say"], str, name)
                    self.assertIsInstance(reply["verified"], bool, name)
                    self.assertLessEqual(len(reply["say"]), 330, f"{name} {value[:20]!r}")
        self.assertLess(time.monotonic() - started, 60)

    def test_none_for_a_field(self):
        tools = self.tools()
        for name, tool in tools.items():
            if not tool.fields:
                continue
            try:
                tool.function(**{field: None for field in tool.fields})
            except ValueError:
                continue
            except Exception as error:  # noqa: BLE001
                self.fail(f"{name}(None) raised {type(error).__name__}: {error}")

    def test_a_deep_folder_is_not_a_problem(self):
        path = self.folder
        for n in range(30):
            path = path / f"level{n}"
        path.mkdir(parents=True)
        (path / "deep.txt").write_text("x")
        self.assertIn("level0", self.say("folder_tree", str(self.folder), "4"))
        self.assertEqual(self.say("count_by_type", str(self.folder)), f"1 file in {self.folder.name}: 1 .txt.")


class ToolTableTests(MachineCase):
    def test_names_fields_and_required(self):
        tools = self.tools()
        self.assertEqual(
            set(tools),
            {
                "cpu_info",
                "memory_info",
                "gpu_info",
                "list_printers",
                "windows_updates",
                "scheduled_tasks",
                "usb_devices",
                "env_variable",
                "folder_tree",
                "file_preview",
                "csv_summary",
                "count_by_type",
            },
        )
        required = {
            "env_variable": ("name",),
            "folder_tree": ("folder",),
            "file_preview": ("path",),
            "csv_summary": ("path",),
            "count_by_type": ("folder",),
        }
        for name, tool in tools.items():
            self.assertEqual(tool.required, required.get(name, ()), name)
            self.assertTrue(set(tool.required) <= set(tool.fields), name)
            self.assertFalse(tool.approval, name)  # nothing here changes anything
            self.assertTrue(tool.description.strip().endswith("."), name)
        self.assertEqual(MachineSkills.ACTIONS, set())

    def test_every_tool_is_called_once(self):
        path = self.write("c.csv", "a,b\n1,2\n3,4\n")
        calls = {
            "cpu_info": (),
            "memory_info": (),
            "gpu_info": (),
            "list_printers": (),
            "windows_updates": (),
            "scheduled_tasks": (),
            "usb_devices": (),
            "env_variable": ("PATH",),
            "folder_tree": (str(self.folder),),
            "file_preview": (str(path),),
            "csv_summary": (str(path),),
            "count_by_type": (str(self.folder),),
        }
        tools = self.tools(fake("one|two"))
        self.assertEqual(set(calls), set(tools))
        for name, args in calls.items():
            reply = tools[name].function(*args)
            self.assertTrue(reply["verified"], f"{name}: {reply['say']}")
            self.assertTrue(reply["say"].strip(), name)

    def test_the_tools_never_write_anything(self):
        path = self.write("keep.txt", "unchanged\n")
        before = sorted(p.name for p in self.folder.iterdir()), path.read_bytes(), path.stat().st_mtime_ns
        tools = self.tools(fake("x|y"))
        for name, args in (
            ("folder_tree", (str(self.folder),)),
            ("file_preview", (str(path),)),
            ("csv_summary", (str(path),)),
            ("count_by_type", (str(self.folder),)),
        ):
            tools[name].function(*args)
        self.assertEqual(
            (sorted(p.name for p in self.folder.iterdir()), path.read_bytes(), path.stat().st_mtime_ns), before
        )


if __name__ == "__main__":
    unittest.main()
