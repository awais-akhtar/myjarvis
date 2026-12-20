import inspect
import os
import stat
import subprocess
import tempfile
import unittest
import zipfile
from pathlib import Path

from jarvis.agent.files_commands import match_files
from jarvis.tools.skills_files import CHUNK, FileSkills

PHRASE_LIST = [
    ("find large files", "find_large_files", {}),
    ("show me files bigger than 2 GB in downloads", "find_large_files", {"folder": "downloads", "min_mb": 2048}),
    ("find duplicate files in my pictures", "find_duplicate_files", {"folder": "pictures"}),
    ("zip my downloads folder", "zip_files", {"folder": "downloads"}),
    ("zip the newest 5 files in downloads", "zip_files", {"newest": 5, "folder": "downloads"}),
    ("zip the invoices folder in documents", "zip_files", {"folder": "documents/invoices"}),
    ("unzip the latest download", "unzip_file", {"name": "latest"}),
    ("unzip photos.zip", "unzip_file", {"name": "photos"}),
    ("show recently changed files", "recent_files", {}),
    ("what files changed today", "recent_files", {"days": 1}),
    ("show recent files from the last 3 days in documents", "recent_files", {"folder": "documents", "days": 3}),
    ("folder size report", "folder_sizes", {}),
    ("what is taking up space in documents", "folder_sizes", {"folder": "documents"}),
    ("organise my desktop", "organise_desktop", {"confirm": False}),
    ("yes, organise my desktop", "organise_desktop", {"confirm": True}),
    ("undo the desktop organise", "undo_organise_desktop", {}),
    ("back up my documents folder", "backup_folder", {"folder": "documents"}),
]
OTHER_LIST = ["zip it", "back up notes.txt", "sort my downloads", "show desktop",
                                    "how big is my downloads", "find files named report", "open downloads"]


def put(path, data=b"x"):
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_bytes(data)
    return path


def link_entry():
    info = zipfile.ZipInfo("link")
    info.external_attr = (stat.S_IFLNK | 0o777) << 16
    return info


class FileSkillTests(unittest.TestCase):
    def setUp(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        tmp = Path(folder.name)
        roots = {name: tmp / name for name in ("downloads", "desktop", "documents", "pictures")}
        for path in roots.values():
            path.mkdir()
        self.skills = FileSkills(tmp / "data", roots)
        self.skills.tmp = tmp

    def test_tools_match_signatures(self):
        skills = self.skills
        tools = skills.tools()
        for tool in tools.values():
            assert set(inspect.signature(tool.function).parameters) == set(tool.fields)
        assert set(tools) >= FileSkills.ACTIONS
        assert all(tools[name].approval for name in FileSkills.ACTIONS)
        assert not tools["organise_desktop"].approval({"confirm": False})
        assert tools["organise_desktop"].approval({"confirm": True})


    def test_reports(self):
        skills = self.skills
        docs = skills.roots["documents"]
        put(docs / "a.bin", b"q" * (2 * CHUNK))
        put(docs / "sub" / "b.bin", b"q" * (2 * CHUNK))
        put(docs / "c.bin", b"z" * (2 * CHUNK))
        old = put(docs / "old.txt")
        os.utime(old, (0, 0))
        assert "3 files over 1 MB" in skills.find_large_files(min_mb=1)["say"]
        said = skills.find_duplicate_files()["say"]
        assert "1 set " in said and "a.bin" in said and "b.bin" in said and "c.bin" not in said
        recent = skills.recent_files("documents")["say"]
        assert "3 files" in recent and "old.txt" not in recent
        assert "Documents, 6" in skills.folder_sizes()["say"]
        assert "sub, 2 MB" in skills.folder_sizes("documents")["say"]


    def test_folder_names_cannot_escape(self):
        skills = self.skills
        for bad in ("..", "downloads/..", "C:\\Windows", "downloads/../..", "nowhere"):
            assert not skills.find_large_files(bad)["verified"]


    @unittest.skipUnless(os.name == "nt", "junctions are a Windows feature")
    def test_junction_is_not_followed(self):
        skills = self.skills
        put(skills.tmp / "outside" / "secret.txt", b"s" * CHUNK)
        link = skills.roots["downloads"] / "link"
        subprocess.run(["cmd", "/c", "mklink", "/J", str(link), str(skills.tmp / "outside")], check=True,
                       capture_output=True)
        assert "no files" in skills.find_large_files("downloads", 1)["say"]
        assert not skills.zip_files("downloads/link")["verified"]
        assert not skills.backup_folder("link")["verified"]


    def test_zip_newest_and_backup_never_overwrite(self):
        skills = self.skills
        downloads = skills.roots["downloads"]
        old = put(downloads / "old.txt")
        os.utime(old, (1000, 1000))
        put(downloads / "new.txt")
        assert skills.zip_files("downloads", 1)["verified"]
        assert skills.zip_files("downloads", 1)["verified"]
        archives = sorted(downloads.glob("*.zip"))
        assert len(archives) == 2
        put(downloads / "photos" / "p.jpg")
        assert skills.zip_files("downloads/photos")["verified"]
        assert skills.backup_folder("downloads")["verified"]
        assert skills.backup_folder("downloads")["verified"]
        assert len(list((skills.roots["documents"] / "Jarvis Backups").glob("*.zip"))) == 2
        assert skills.backup_folder("documents")["verified"] is False  # only holds backups


    def test_unzip_new_folder(self):
        skills = self.skills
        downloads = skills.roots["downloads"]
        put(downloads / "pack" / "keep.txt", b"mine")
        with zipfile.ZipFile(downloads / "pack.zip", "w") as archive:
            archive.writestr("a/b.txt", "hello")
        assert skills.unzip_file("pack")["verified"]
        assert (downloads / "pack (2)" / "a" / "b.txt").read_text() == "hello"
        assert (downloads / "pack" / "keep.txt").read_bytes() == b"mine"


    def test_unzip_refuses_unsafe(self):
        skills = self.skills
        downloads = skills.roots["downloads"]
        for entry in ["../evil.txt", "/abs.txt", "c:/x.txt", "a/..\\..\\evil.txt", "nul.txt", "a/.. /x",
                      "file.txt:stream", link_entry()]:
            with zipfile.ZipFile(downloads / "bad.zip", "w") as archive:
                archive.writestr(entry, "x")
            assert not skills.unzip_file("bad")["verified"]
            assert [p.name for p in downloads.iterdir()] == ["bad.zip"]
            assert not (skills.tmp / "evil.txt").exists()


    def test_unzip_refuses_bomb_and_cleans_up(self):
        skills = self.skills
        downloads = skills.roots["downloads"]
        with zipfile.ZipFile(downloads / "bomb.zip", "w", zipfile.ZIP_DEFLATED) as archive:
            archive.writestr("big", b"\0" * (101 * CHUNK))
        assert "expands" in skills.unzip_file("bomb")["say"]
        with zipfile.ZipFile(downloads / "twice.zip", "w") as archive:
            archive.writestr("A.txt", "1")
            archive.writestr("a.txt", "2")
        result = skills.unzip_file("twice")
        if os.name == "nt":
            assert not result["verified"] and not (downloads / "twice").exists()


    def test_organise_desktop_and_undo(self):
        skills = self.skills
        desktop = skills.roots["desktop"]
        for name in ("a.pdf", "b.png", "game.lnk", "c.pdf"):
            put(desktop / name, name.encode())
        put(desktop / "Documents" / "c.pdf", b"other")
        assert "Nothing has moved" in skills.organise_desktop(confirm=True)["say"]  # no preview yet
        assert (desktop / "a.pdf").exists()
        put(desktop / "late.pdf")  # arrived after the preview, so it stays
        assert skills.organise_desktop(confirm=True)["verified"]
        assert (desktop / "Documents" / "a.pdf").exists() and (desktop / "Pictures" / "b.png").exists()
        assert (desktop / "late.pdf").exists() and (desktop / "game.lnk").exists()
        assert (desktop / "c.pdf").read_bytes() == b"c.pdf"
        assert (desktop / "Documents" / "c.pdf").read_bytes() == b"other"
        put(desktop / "b.png", b"new")  # the old name is taken: undo must not overwrite
        assert not skills.undo_organise_desktop()["verified"]
        assert (desktop / "a.pdf").exists() and (desktop / "b.png").read_bytes() == b"new"
        (desktop / "b.png").unlink()
        assert skills.undo_organise_desktop()["verified"]
        assert (desktop / "b.png").read_bytes() == b"b.png" and not (desktop / "Pictures").exists()
        assert not skills.undo_organise_desktop()["verified"]


    def test_phrases(self):
        skills = self.skills
        for phrase, name, args in PHRASE_LIST:
            call = match_files(phrase)
            assert (call.name, call.arguments) == (name, args), phrase
            skills.tools()[name].validate(call.arguments)


    def test_leaves_other_commands(self):
        for phrase in OTHER_LIST:
            assert match_files(phrase) is None, phrase
