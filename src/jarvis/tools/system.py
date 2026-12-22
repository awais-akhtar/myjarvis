"""Workspace files and Windows system actions: audio, status readouts, screenshots and locking the screen."""
import os
import shutil
import subprocess
from datetime import datetime
from pathlib import Path

from ..util.files import is_link
from . import child_process

# Each volume key press moves the level by two points, so five presses make a noticeable step.
MEDIA_KEYS = {"stop": 1, "playpause": 1, "nexttrack": 1, "prevtrack": 1,
              "volumemute": 1, "volumeup": 5, "volumedown": 5}
# Fixed read-only PowerShell, one per topic. Nothing a user or model says is ever placed inside a script.
INFO_SCRIPTS = {
    "battery": ("$b = Get-CimInstance Win32_Battery; if ($b) { \"Battery at $($b.EstimatedChargeRemaining) percent\" } "
                "else { 'This computer has no battery' }"),
    "disk": ("Get-PSDrive -PSProvider FileSystem | Where-Object { $_.Used -ne $null } | ForEach-Object { "
             "\"$($_.Name): $([math]::Round($_.Free/1GB,1)) GB free of "
             "$([math]::Round(($_.Used+$_.Free)/1GB,1)) GB\" }"),
    "ip": ("Get-NetIPAddress -AddressFamily IPv4 | Where-Object { $_.IPAddress -notlike '169.*' -and "
           "$_.IPAddress -ne '127.0.0.1' } | ForEach-Object { $_.IPAddress }"),
    "name": "$env:COMPUTERNAME",
    "apps": "Get-Process | Where-Object { $_.MainWindowTitle } | Select-Object -ExpandProperty ProcessName -Unique",
    "uptime": ("$t = (Get-Date) - (Get-CimInstance Win32_OperatingSystem).LastBootUpTime; "
               "\"Up for $($t.Days) days, $($t.Hours) hours and $($t.Minutes) minutes\""),
    "cpu": "$c = (Get-CimInstance Win32_Processor | Measure-Object LoadPercentage -Average).Average; "
           "\"CPU is at $([math]::Round($c)) percent\"",
    "processor": "(Get-CimInstance Win32_Processor).Name",
    "memory": ("$o = Get-CimInstance Win32_OperatingSystem; $t = $o.TotalVisibleMemorySize / 1MB; "
               "$f = $o.FreePhysicalMemory / 1MB; \"Memory: $([math]::Round($t - $f, 1)) GB used of "
               "$([math]::Round($t, 1)) GB\""),
    "os": "$o = Get-CimInstance Win32_OperatingSystem; \"$($o.Caption) build $($o.BuildNumber)\"",
    "user": "$env:USERNAME",
    "timezone": "(Get-TimeZone).DisplayName",
    "resolution": ("Add-Type -AssemblyName System.Windows.Forms; "
                   "$s = [System.Windows.Forms.Screen]::PrimaryScreen.Bounds; \"$($s.Width) by $($s.Height) pixels\""),
    "gpu": "(Get-CimInstance Win32_VideoController | ForEach-Object { $_.Name }) -join ', '",
    "internet": ("$c = (Get-NetConnectionProfile | Select-Object -First 1).IPv4Connectivity; "
                 "if ($c -eq 'Internet') { 'Online' } elseif ($c) { \"Connected, but not to the internet ($c)\" } "
                 "else { 'Offline' }"),
    "printers": "$p = (Get-Printer | ForEach-Object { $_.Name }) -join ', '; if ($p) { $p } else { 'No printers' }",
    "downloads": ("$s = (Get-ChildItem \"$env:USERPROFILE\\Downloads\" -Recurse -File -ErrorAction SilentlyContinue "
                  "| Measure-Object Length -Sum).Sum; \"Downloads is $([math]::Round($s / 1GB, 2)) GB\""),
    "wifi": ("$o = netsh wlan show interfaces | Out-String; if ($o -match 'location permission') { "
             "'Windows hides the Wi-Fi name until Location services are on (Settings, Privacy and security, "
             "Location).' } else { $o -split \"`n\" | Select-String '^\\s+SSID\\s' | "
             "ForEach-Object { ($_ -split ':',2)[1].Trim() } }"),
}
INFO_TIMEOUT_SECONDS = 20
BRIGHTNESS_STEP = 10
FOLDERS = {"downloads": "Downloads", "documents": "Documents", "desktop": "Desktop", "pictures": "Pictures",
           "music": "Music", "videos": "Videos"}
# File types that open in a viewer or editor. Anything that Windows would execute is left out.
SEARCH_RESULT_LIMIT = 20
SEARCH_FILE_LIMIT = 5000
SEARCH_TEXT_BYTES = 1_000_000
TEXT_TYPES = {".txt", ".md", ".csv", ".json", ".py", ".log", ".html", ".xml", ".yml", ".yaml", ".ini"}
OPENABLE = {".txt", ".md", ".csv", ".pdf", ".docx", ".xlsx", ".pptx", ".png", ".jpg", ".jpeg", ".gif"}


class Workspace:
    def __init__(self, root: Path):
        self.root = root.resolve()

    def resolve(self, path: str) -> Path:
        target = (self.root / path).resolve()
        if not target.is_relative_to(self.root):
            raise ValueError("Path is outside the configured workspace")
        return target

    def list_files(self, path: str = "."):
        target = self.resolve(path)
        return [{"name": p.name, "directory": p.is_dir()} for p in sorted(target.iterdir())][:200]

    def _walk(self, *, require_complete=False):
        """Workspace files, skipping hidden folders, links and junctions, up to a fixed count."""
        seen = 0
        def unavailable(error):
            if require_complete:
                raise ValueError("Some folders could not be checked. Specify the full file path.") from error

        for folder, names, files in os.walk(self.root, onerror=unavailable):
            names[:] = [n for n in names if not n.startswith(".") and not is_link(Path(folder, n))]
            for name in files:
                seen += 1
                if seen > SEARCH_FILE_LIMIT:
                    if require_complete:
                        raise ValueError("The workspace search limit was reached. Specify the full file path.")
                    return
                path = Path(folder, name)
                if not is_link(path):
                    yield path

    def unique_document(self, name: str):
        """Recover a bare document name only when the bounded workspace scan proves uniqueness."""
        if Path(name).name != name or name.startswith(".") or ":" in name:
            return None
        match = None
        for path in self._walk(require_complete=True):
            if path.name.casefold() != name.casefold():
                continue
            if match is not None:
                raise ValueError(f"Several files are named {name}. Specify the folder.")
            match = self.resolve(str(path))
        return match

    def find_files(self, query: str, content: bool = False):
        """Files whose name, or with ``content`` whose text, contains ``query``; newest first, at most 20."""
        needle = query.strip().casefold()
        if not needle:
            raise ValueError("Say what to look for")
        hits = []
        for path in self._walk():
            if content:
                if path.suffix.lower() not in TEXT_TYPES or path.stat().st_size > SEARCH_TEXT_BYTES:
                    continue
                try:
                    found = needle in path.read_text(encoding="utf-8", errors="ignore").casefold()
                except OSError:
                    continue
            else:
                found = needle in path.name.casefold()
            if found:
                hits.append(path)
        hits.sort(key=lambda p: p.stat().st_mtime, reverse=True)
        names = [str(p.relative_to(self.root)) for p in hits[:SEARCH_RESULT_LIMIT]]
        kind = "mention" if content else "match"
        say = (f"{len(hits)} file{'s' if len(hits) != 1 else ''} {kind} {query!r}: " + ", ".join(names[:5])
               if hits else f"No files {kind} {query!r}.")
        return {"files": names, "count": len(hits), "say": say, "verified": True}

    def file_info(self, path: str):
        """Size, line and word counts and last change of one workspace file."""
        target = self.resolve(path)
        if not target.is_file():
            raise ValueError(f"No file named {path!r} in the workspace")
        size = target.stat().st_size
        modified = datetime.fromtimestamp(target.stat().st_mtime)
        say = f"{target.name} is {size:,} bytes, changed {modified:%d %B %Y at %H:%M}"
        details = {"size": size, "verified": True}
        if target.suffix.lower() in TEXT_TYPES and size <= SEARCH_TEXT_BYTES:
            text = target.read_text(encoding="utf-8", errors="ignore")
            details.update(lines=len(text.splitlines()), words=len(text.split()))
            say += f", {details['lines']} lines and {details['words']} words"
        return {**details, "say": say + "."}

    def read_file(self, path: str):
        target = self.resolve(path)
        with target.open("r", encoding="utf-8") as stream:
            return {"text": stream.read(16000)}

    def write_file(self, path: str, text: str):
        target = self.resolve(path)
        target.write_text(text, encoding="utf-8")
        return {"written": str(target.relative_to(self.root)), "say": f"Saved {target.name}."}

    def file_task(self, action: str, path: str, target: str = ""):
        """Create, copy, move or open one workspace item. Nothing is overwritten or deleted."""
        source = self.resolve(path)
        if action == "folder":
            source.mkdir(parents=True, exist_ok=True)
            return {"folder": self._relative(source), "verified": source.is_dir(), "say": f"Created {source.name}."}
        if action == "append":
            source.parent.mkdir(parents=True, exist_ok=True)
            with source.open("a", encoding="utf-8") as stream:
                stream.write(target.rstrip("\n") + "\n")
            saved = source.read_text(encoding="utf-8").rstrip("\n")
            return {"appended": self._relative(source), "verified": saved.endswith(target.rstrip("\n")),
                    "say": "Added to your notes."}
        if action == "create":
            source.parent.mkdir(parents=True, exist_ok=True)
            with source.open("x", encoding="utf-8") as stream:
                stream.write(target)
            return {"created": self._relative(source), "verified": source.read_text(encoding="utf-8") == target,
                    "say": f"Created {source.name}."}
        if not source.is_file():
            raise ValueError(f"No file named {path!r} in the workspace")
        if action == "open":
            if source.suffix.lower() not in OPENABLE:
                raise ValueError(f"Jarvis does not open {source.suffix or 'extensionless'} files")
            os.startfile(source)
            return {"opened": self._relative(source), "say": f"Opened {source.name}."}
        if action not in {"copy", "move"}:
            raise ValueError("File actions are folder, create, append, copy, move and open")
        destination = self.resolve(target)
        if destination.is_dir() or not destination.suffix:
            destination = self.resolve(str(destination / source.name))
        if destination.exists():
            raise ValueError("That file already exists; choose a new name")
        destination.parent.mkdir(parents=True, exist_ok=True)
        (shutil.copy2 if action == "copy" else shutil.move)(source, destination)
        return {action: self._relative(destination),
                "verified": destination.is_file() and source.exists() == (action == "copy"),
                "say": f"{'Copied' if action == 'copy' else 'Moved'} {source.name} to {self._relative(destination)}."}

    def save_screenshot(self):
        """Save every screen to a new PNG in the workspace's screenshots folder."""
        from PIL import ImageGrab
        folder = self.root / "screenshots"
        folder.mkdir(exist_ok=True)
        target = folder / f"screenshot-{datetime.now():%Y%m%d-%H%M%S}.png"
        ImageGrab.grab(all_screens=True).save(target)
        verified = target.is_file() and target.read_bytes()[:4] == b"\x89PNG"
        return {"saved": self._relative(target), "verified": verified, "say": f"Saved {self._relative(target)}"}

    def _relative(self, path: Path) -> str:
        return path.relative_to(self.root).as_posix()


def system_info(topic: str):
    """Read one fact about this computer. Topics are fixed; the answer is the script's own output."""
    if topic not in INFO_SCRIPTS:
        raise ValueError("Topics: " + ", ".join(INFO_SCRIPTS))
    text = child_process.powershell(INFO_SCRIPTS[topic], INFO_TIMEOUT_SECONDS, strict=True)
    if not text:
        raise RuntimeError(f"No {topic} information is available")
    return {"topic": topic, "say": text, "verified": True}


REPORT_TOPICS = ("battery", "memory", "cpu", "disk", "uptime", "internet")


def system_report():
    """A one-message health summary: each topic is read on its own, so one failing reading is skipped."""
    lines = []
    for topic in REPORT_TOPICS:
        try:
            lines.append(system_info(topic)["say"])
        except (RuntimeError, ValueError, subprocess.TimeoutExpired, OSError):
            continue
    if not lines:
        raise RuntimeError("No system information is available")
    return {"say": " | ".join(" / ".join(line.splitlines()) for line in lines), "verified": True}


# Without this, text in other alphabets comes back from PowerShell as question marks.
READ_CLIPBOARD = "[Console]::OutputEncoding = [Text.UTF8Encoding]::new($false); Get-Clipboard -Raw"


def _powershell(script: str, text: str = "") -> str:
    """Run a fixed script that must succeed; user text reaches it only through the environment, never the script."""
    return child_process.powershell(script, INFO_TIMEOUT_SECONDS, text, strict=True)


def clipboard(action: str, text: str = ""):
    """Read, replace or clear the text on the clipboard."""
    if action == "read":
        content = _powershell(READ_CLIPBOARD)
        return {"text": content[:2000], "say": content[:500] or "The clipboard has no text.", "verified": True}
    if action == "set":
        _powershell("Set-Clipboard -Value $env:JARVIS_TEXT", text[:5000])
        return {"say": "Copied to the clipboard.", "verified": _powershell(READ_CLIPBOARD) == text.strip()[:5000]}
    if action == "clear":
        _powershell("Set-Clipboard -Value $null")
        return {"say": "Clipboard cleared.", "verified": not _powershell(READ_CLIPBOARD)}
    raise ValueError("Clipboard actions are read, set and clear")


def brightness(action: str, level: int = 0):
    """Change the built-in display's brightness: up, down or set to a level from 0 to 100."""
    read = "(Get-CimInstance -Namespace root/WMI -ClassName WmiMonitorBrightness).CurrentBrightness"
    try:
        current = int(_powershell(read).splitlines()[0])
    except (RuntimeError, ValueError, IndexError) as exc:
        raise RuntimeError("This display does not report brightness, so Windows cannot change it from here") from exc
    if action == "get":
        return {"brightness": current, "say": f"Brightness is {current} percent.", "verified": True}
    target = {"up": current + BRIGHTNESS_STEP, "down": current - BRIGHTNESS_STEP, "set": level}.get(action)
    if target is None:
        raise ValueError("Brightness actions are up, down and set")
    target = max(0, min(100, target))
    _powershell("Invoke-CimMethod -InputObject (Get-CimInstance -Namespace root/WMI "
                "-ClassName WmiMonitorBrightnessMethods) -MethodName WmiSetBrightness "
                f"-Arguments @{{Timeout = 1; Brightness = {int(target)}}} | Out-Null")
    observed = int(_powershell(read).splitlines()[0])
    return {"brightness": observed, "say": f"Brightness is {observed} percent.",
            "verified": abs(observed - target) <= 2}


def open_folder(name: str):
    """Open one of the user's standard folders in File Explorer."""
    if name not in FOLDERS:
        raise ValueError("Folders: " + ", ".join(FOLDERS))
    path = Path.home() / FOLDERS[name]
    if not path.is_dir():
        raise ValueError(f"There is no {FOLDERS[name]} folder")
    os.startfile(path)
    return {"opened": str(path), "say": f"Opened {FOLDERS[name]}."}


def lock_screen():
    import ctypes
    if not ctypes.windll.user32.LockWorkStation():
        raise RuntimeError("Windows refused to lock the screen")
    return {"locked": True, "say": "Locked."}


def volume(level: int, app: str = ""):
    if not 0 <= level <= 100:
        raise ValueError("Volume must be between 0 and 100")
    from .machine import _endpoint, app_mixer
    if app:
        mixer = app_mixer(app).SimpleAudioVolume
        mixer.SetMasterVolume(level / 100, None)
        observed = round(mixer.GetMasterVolume() * 100)
    else:
        endpoint = _endpoint()
        endpoint.SetMasterVolumeLevelScalar(level / 100, None)
        observed = round(endpoint.GetMasterVolumeLevelScalar() * 100)
    return {"volume": observed, "say": f"Volume is {observed} percent.", "verified": abs(observed - level) <= 1}


def media_key(key: str):
    import pyautogui
    if key not in MEDIA_KEYS:
        raise ValueError("Unsupported media key")
    pyautogui.press(key, presses=MEDIA_KEYS[key])
    return {"pressed": key, "say": "Done."}

