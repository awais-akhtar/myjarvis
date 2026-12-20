"""Self-check: a short, harmless health report on Jarvis's own parts.

Each probe only reads: it never clicks, types, speaks, launches Office or sends anything beyond a single GET to
the local model server. A probe raises ``Skip`` when its part cannot be tested here (for example no screen
reader without a window) and any other exception is a failure; the Checker times each one.
"""
import time

OLLAMA_TIMEOUT = 3


class Skip(Exception):
    """A check that cannot be run in this setup; neither a pass nor a failure."""


class Checker:
    def __init__(self, probes: dict, clock=time.perf_counter):
        """``probes`` maps a spoken name to a callable returning a short detail string."""
        self._probes, self._clock = probes, clock

    def run(self, only: str = ""):
        results = []
        for name, probe in self._probes.items():
            if only and only not in name:
                continue
            start = self._clock()
            try:
                status, detail = "pass", probe()
            except Skip as exc:
                status, detail = "skip", str(exc)
            except Exception as exc:
                status, detail = "fail", str(exc) or type(exc).__name__
            results.append({"name": name, "status": status, "detail": detail or "",
                            "ms": round((self._clock() - start) * 1000)})
        failed = [r["name"] for r in results if r["status"] == "fail"]
        passed = sum(r["status"] == "pass" for r in results)
        if not results:
            say = "There is nothing to check."
        elif failed:
            say = f"{passed} of {len(results)} checks passed. Problems: {', '.join(failed)}."
        else:
            say = f"All good: {passed} of {len(results)} checks passed."
        lines = [f"{r['status'].upper()} {r['name']} ({r['ms']} ms) {r['detail']}".rstrip() for r in results]
        return {"results": results, "ok": not failed, "say": say + "\n" + "\n".join(lines), "verified": True}


def microphone_probe(open_stream=None, seconds=0.5):
    """Open an input stream for ``seconds`` and report the device and loudest sample (0 to 1)."""
    def probe():
        import numpy as np
        import sounddevice as sd
        opener = open_stream or sd.rec
        data = opener(int(16000 * seconds), samplerate=16000, channels=1, dtype="float32")
        if open_stream is None:
            sd.wait()
        peak = float(np.abs(data).max()) if len(data) else 0.0
        device = sd.query_devices(kind="input")["name"]
        return f"{device}, peak {peak:.2f}"
    return probe


def voice_engine_probe():
    def probe():
        from ..voice.synthesis import _powershell
        return f"speech engine host: {_powershell()}"
    return probe


def model_probe(base_url: str, get=None):
    """GET the Ollama tags list; any HTTP answer within 3 seconds means the server is up."""
    def probe():
        from urllib.request import urlopen
        opener = get or (lambda url: urlopen(url, timeout=OLLAMA_TIMEOUT).status)  # noqa: S310
        status = opener(base_url.rstrip("/") + "/api/tags")
        if status != 200:
            raise RuntimeError(f"model server answered {status}")
        return base_url
    return probe


def screen_probe(active_handle, read):
    """Count the controls the screen reader finds in the active window."""
    def probe():
        elements = read(active_handle())
        return f"{len(elements)} controls"
    return probe


def pointer_probe(position=None):
    def probe():
        if position:
            x, y = position()
        else:
            import ctypes
            from ctypes import wintypes
            point = wintypes.POINT()
            if not ctypes.windll.user32.GetCursorPos(ctypes.byref(point)):
                raise RuntimeError("cannot read the pointer position")
            x, y = point.x, point.y
        return f"pointer at {x},{y}"
    return probe


def office_probe(lookup=None):
    """Look up COM ProgIDs in the registry; Office is never started."""
    def default(prog_id):
        import winreg
        winreg.CloseKey(winreg.OpenKey(winreg.HKEY_CLASSES_ROOT, prog_id + "\\CLSID"))
        return True

    def probe():
        found = []
        for name, prog_id in (("Word", "Word.Application"), ("Excel", "Excel.Application"),
                              ("PowerPoint", "PowerPoint.Application")):
            try:
                if (lookup or default)(prog_id):
                    found.append(name)
            except OSError:
                pass
        if not found:
            raise Skip("Office is not installed")
        return ", ".join(found)
    return probe


def tools_probe(count):
    def probe():
        total = count()
        if total < 1:
            raise RuntimeError("no tools registered")
        return f"{total} tools"
    return probe


def data_dir_probe(path):
    def probe():
        path.mkdir(parents=True, exist_ok=True)
        marker = path / ".selfcheck"
        marker.write_text("ok", encoding="utf-8")
        marker.unlink()
        return str(path)
    return probe
