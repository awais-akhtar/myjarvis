"""Saved personal details for filling forms, and a tidy-up of the Downloads folder.

Hard limits, kept in one place so they are easy to check:
- Passwords, payment and bank details, identity numbers and dates of birth are never saved, never typed and never
  even matched. A control Windows marks as a password box is left alone whatever its name.
- Filling shows exactly what will be typed first, types only that, and never presses any button.
- Sorting only moves loose files into folders. It never deletes, never overwrites and never touches folders.
"""
import json
import re
import time
from pathlib import Path

from . import desktop

# --- saved details ---------------------------------------------------------------------------------------------

SENSITIVE = re.compile(
    r"pass(?:word|code|phrase)|\bpin\b|\bcv[vcn]\b|security (?:code|answer|question)|card|credit|debit|expir|"
    r"\biban\b|\bswift\b|\bbic\b|account (?:number|no\b)|routing|sort code|bank|\bssn\b|social security|"
    r"national (?:id|insurance|identity)|passport|birth|\bdob\b|maiden|licen[cs]e number|driver|tax (?:id|number)|"
    r"\bnin\b|secret|\botp\b|one[- ]time|verification code|token|api key", re.I)
ALIASES = {
    "name": ("name", "full name"), "first_name": ("first name", "given name", "forename"),
    "last_name": ("last name", "surname", "family name"), "email": ("email", "email address", "e-mail"),
    "phone": ("phone", "phone number", "mobile", "mobile number", "telephone", "cell", "cell number"),
    "address1": ("address", "street address", "address line 1", "home address"),
    "address2": ("address line 2",), "city": ("city", "town"),
    "postcode": ("postcode", "post code", "postal code", "zip", "zip code"), "country": ("country",),
    "company": ("company", "employer", "organisation", "organization"),
    "job_title": ("job title", "job", "occupation", "position"),
}
LABELS = {key: label[0] for key, label in ALIASES.items()}
LABELS.update({"first_name": "first name", "last_name": "last name", "address1": "address",
               "address2": "address line 2", "job_title": "job title"})
BY_LABEL = {label: key for key, labels in ALIASES.items() for label in labels}
MAX_VALUE = 120
EVERYTHING = {"all", "everything", "all details", "saved details", "all my details"}


def _luhn(digits: str) -> bool:
    total = 0
    for place, char in enumerate(reversed(digits)):
        value = int(char) * (2 if place % 2 else 1)
        total += value - 9 if value > 9 else value
    return total % 10 == 0


def looks_like_card(value: str) -> bool:
    digits = re.sub(r"[ -]", "", value)
    return digits.isdigit() and 13 <= len(digits) <= 19 and _luhn(digits)


def field_for(label: str) -> str | None:
    """The profile key a spoken label means, or None."""
    return BY_LABEL.get(re.sub(r"^(?:my|the) ", "", label.strip().lower()).replace("-", " ") or "")


class DetailsBook:
    """A small JSON file of the user's own contact details."""

    def __init__(self, data_dir):
        self.path = Path(data_dir) / "details.json"

    def _read(self) -> dict:
        try:
            data = json.loads(self.path.read_text(encoding="utf-8"))
        except (OSError, ValueError):
            return {}
        return {k: v for k, v in data.items() if k in ALIASES and isinstance(v, str)} if isinstance(data, dict) else {}

    def _write(self, data: dict):
        self.path.parent.mkdir(parents=True, exist_ok=True)
        self.path.write_text(json.dumps(data, indent=2), encoding="utf-8")

    def values(self) -> dict:
        return self._read()

    def save(self, field: str, value: str):
        if SENSITIVE.search(field):
            raise ValueError("I never save passwords, payment, bank, identity or birth details")
        key = field_for(field)
        value = value.strip().strip("'\"")
        if key is None:
            raise ValueError("I can save name, first name, last name, email, phone, address, city, postcode, "
                             "country, company and job title")
        if not value or len(value) > MAX_VALUE or re.search(r"[\x00-\x1f]", value):
            raise ValueError("That value is empty, too long or has control characters")
        if looks_like_card(value) or SENSITIVE.search(value):
            raise ValueError("That looks like a payment or secret detail, which I never save")
        if key == "email" and not re.fullmatch(r"[^@\s]+@[^@\s]+\.[^@\s]+", value):
            raise ValueError("That does not look like an email address")
        if self.path.exists():
            try:
                json.loads(self.path.read_text(encoding="utf-8"))
            except (OSError, ValueError):  # saving now would overwrite every other saved detail
                raise ValueError(f"I cannot read {self.path}, so I left it untouched") from None
        data = self._read()
        data[key] = value
        self._write(data)
        return {"saved": key, "say": f"Saved your {LABELS[key]}.", "verified": self._read().get(key) == value}

    def list(self, show: bool = False):
        data = self._read()
        if not data:
            return {"fields": [], "say": "I have no details saved.", "verified": True}
        if show:
            said = "; ".join(f"{LABELS[k]}: {v}" for k, v in data.items())
            return {"fields": list(data), "say": "Saved details: " + said, "verified": True}
        names = ", ".join(LABELS[k] for k in data)
        return {"fields": list(data), "say": f"I have saved: {names}. Say 'show my details' to see them.",
                "verified": True}

    def forget(self, field: str):
        data = self._read()
        if field.strip().lower() in EVERYTHING:
            self._write({})
            return {"say": "Forgot all your saved details.", "verified": not self._read()}
        key = field_for(field)
        if key is None or key not in data:
            raise ValueError("I have nothing saved under that name")
        del data[key]
        self._write(data)
        return {"say": f"Forgot your {LABELS[key]}.", "verified": key not in self._read()}


# --- filling forms ---------------------------------------------------------------------------------------------

_FIELD_PATTERNS = (  # order matters: the more specific wording comes first
    ("first_name", r"first ?name|given ?name|forename"),
    ("last_name", r"last ?name|surname|family ?name"),
    ("email", r"e ?mail"),
    ("address2", r"address ?(?:line ?)?2|apartment|\bapt\b|suite|flat"),
    ("address1", r"address(?: ?line ?1)?|street"),
    ("phone", r"phone|mobile|telephone|\btel\b|\bcell\b"),
    ("city", r"city|town"),
    ("postcode", r"zip|post ?code|postal"),
    ("country", r"country"),
    ("company", r"company|organi[sz]ation|employer"),
    ("job_title", r"job ?title|occupation|position"),
    ("name", r"(?:your |full |contact )?name"),
)
_SKIPPED_NAMES = re.compile(r"user ?name|login|file ?name|domain|nick ?name|display ?name|search|find", re.I)


def field_of_control(name: str) -> str | None:
    """Which saved detail a control's accessible name asks for, or None when it asks for something else."""
    spaced = re.sub(r"[_*:-]|\(.*?\)", " ", name).strip()
    plain = re.sub(r"\s+", " ", spaced).lower()
    if not plain or SENSITIVE.search(plain) or _SKIPPED_NAMES.search(plain):
        return None
    for key, pattern in _FIELD_PATTERNS:
        if key == "name":
            if re.fullmatch(pattern, plain):
                return key
        elif re.search(pattern, plain):
            return key
    return None


class FormFiller:
    """Reads the text boxes of the window in front and types saved details into the ones that ask for them."""

    def __init__(self, controls, book: DetailsBook):
        self.controls, self.book = controls, book
        self._previewed: tuple | None = None

    def _plan(self, handle: int):
        """(fields to fill, names left empty, names left alone) for the window."""
        profile = self.book.values()
        if not profile:
            raise ValueError("I have no saved details yet; say 'save my phone number as ...' first")
        seen = self.controls.observe(handle)
        fill, empty, alone, counts = [], [], [], {}
        for control in seen["controls"]:
            if control["type"] != "Edit" or not control["name"]:
                continue
            name = control["name"]
            if control["password"] or SENSITIVE.search(name):
                alone.append(name)
                continue
            if not control["enabled"]:
                continue
            counts[name] = counts.get(name, 0) + 1  # two boxes with one name are told apart by their order
            key = field_of_control(name)
            if key and key in profile and not self._holds_text(control["ref"]):
                fill.append((name, counts[name], key, profile[key]))
            else:
                empty.append(name)
        return seen["title"], fill, empty, alone

    def _holds_text(self, ref: str) -> bool:
        """A box that already has something in it is the user's work; it is never overwritten."""
        try:
            return bool(self.controls.targets[ref].wrapper.get_value())
        except Exception:
            return False

    def fill_form(self, handle: int = 0, confirm: bool = False):
        handle = handle or desktop.target_window().get("handle", 0)
        if not handle:
            raise ValueError("Bring the form to the front first")
        title, fill, empty, alone = self._plan(handle)
        if not fill:
            raise ValueError("I found no text boxes here that match your saved details")
        plan = (handle, tuple((n, o, k, v) for n, o, k, v in fill))
        if not confirm or plan != self._previewed:
            self._previewed = plan
            lines = "; ".join(f"{name}: {value}" for name, _, _, value in fill)
            left = f" Left empty: {', '.join(empty[:6])}." if empty else ""
            kept = f" Left alone for you: {', '.join(alone[:4])}." if alone else ""
            changed = " The form changed since I last showed you." if confirm else ""
            return {"preview": [(name, value) for name, _, _, value in fill], "typed": False, "verified": True,
                    "say": f"In '{title}' I would type: {lines}.{left}{kept} I will not press any button."
                           f"{changed} Say 'yes fill the form' to type this."}
        typed, failed = [], []
        for name, occurrence, _, value in fill:
            ref = self._find(handle, name, occurrence)
            if ref is None:
                failed.append(name)
                continue
            done = self.controls.act(ref, "set_text", value)
            (typed if done.get("value_verified") else failed).append(name)
        self._previewed = None
        said = f"Filled {len(typed)} fields in '{title}'. I pressed no buttons; please check and submit it yourself."
        if failed:
            said += f" These did not take: {', '.join(failed)}."
        return {"typed": typed, "failed": failed, "say": said, "verified": bool(typed) and not failed}

    def _find(self, handle: int, name: str, occurrence: int) -> str | None:
        seen, count = self.controls.observe(handle), 0
        for control in seen["controls"]:
            if control["type"] == "Edit" and control["name"] == name and not control["password"]:
                count += 1
                if count == occurrence:
                    return control["ref"]
        return None


# --- tidying Downloads -----------------------------------------------------------------------------------------

CATEGORIES = {
    "Images": "jpg jpeg png gif bmp webp svg heic tif tiff ico",
    "Documents": "pdf doc docx txt rtf odt md epub",
    "Spreadsheets": "xls xlsx csv ods",
    "Presentations": "ppt pptx odp key",
    "Archives": "zip rar 7z tar gz tgz bz2 xz",
    "Installers": "exe msi",
    "Videos": "mp4 mkv avi mov wmv webm flv m4v",
    "Audio": "mp3 wav flac aac ogg m4a wma",
}
FOLDER_OF = {f".{ext}": folder for folder, exts in CATEGORIES.items() for ext in exts.split()}
PARTIAL = {".crdownload", ".part", ".tmp", ".download", ".partial", ".opdownload"}
MANIFEST = ".jarvis-sort-manifest.json"
RECENT_SECONDS, MAX_FILES = 120, 500


class DownloadSorter:
    """Moves loose files in the top level of Downloads into folders by type, and can put them back."""

    def __init__(self, folder=None, clock=time.time):
        self.folder = Path(folder) if folder else Path.home() / "Downloads"
        self.clock = clock

    def _plan(self):
        if not self.folder.is_dir():
            raise ValueError("There is no Downloads folder")
        moves, held_back = [], 0
        for item in sorted(self.folder.iterdir()):
            try:
                if (not item.is_file() or item.is_symlink() or item.name.startswith(".")
                        or item.name.lower() == "desktop.ini"):
                    continue
                folder = FOLDER_OF.get(item.suffix.lower())
                if folder is None or item.suffix.lower() in PARTIAL:
                    continue
                if self.clock() - item.stat().st_mtime < RECENT_SECONDS:
                    held_back += 1  # possibly still arriving
                    continue
                if (self.folder / folder).exists() and not (self.folder / folder).is_dir():
                    continue
                moves.append((item, folder))
            except OSError:
                continue
        return moves[:MAX_FILES], held_back

    @staticmethod
    def _free(target: Path) -> Path:
        number = 2
        candidate = target
        while candidate.exists():
            candidate = target.with_name(f"{target.stem} ({number}){target.suffix}")
            number += 1
        return candidate

    def sort(self, confirm: bool = False):
        moves, held_back = self._plan()
        if not moves:
            return {"counts": {}, "say": "Nothing in Downloads needs sorting.", "verified": True}
        counts = {}
        for _, folder in moves:
            counts[folder] = counts.get(folder, 0) + 1
        summary = ", ".join(f"{n} to {folder}" for folder, n in counts.items())
        wait = f" {held_back} very recent files are left alone." if held_back else ""
        if not confirm:
            return {"counts": counts, "moved": False, "verified": True,
                    "say": f"I would move {len(moves)} files: {summary}.{wait} Nothing is deleted or replaced. "
                           "Say 'yes sort my downloads' to do it."}
        made, done = [], []
        for item, folder in moves:
            target_dir = self.folder / folder
            if not target_dir.exists():
                target_dir.mkdir()
                made.append(folder)
            target = self._free(target_dir / item.name)
            try:
                item.rename(target)  # a plain rename refuses to replace anything that appeared meanwhile
            except OSError:
                continue
            done.append({"from": str(item), "to": str(target)})
        runs = self._runs()
        runs.append({"moves": done, "created": made})
        (self.folder / MANIFEST).write_text(json.dumps(runs, indent=2), encoding="utf-8")
        return {"counts": counts, "moved": len(done), "verified": len(done) == len(moves),
                "say": f"Moved {len(done)} files: {summary}.{wait} Say 'undo the sort' to put them back."}

    def _runs(self) -> list:
        try:
            runs = json.loads((self.folder / MANIFEST).read_text(encoding="utf-8"))
        except (OSError, ValueError):
            return []
        return runs if isinstance(runs, list) else []

    def undo(self):
        """Put the last sort's files back, only those still where they were put and with nothing in their way."""
        runs = self._runs()
        if not runs:
            raise ValueError("There is no sort to undo")
        run = runs.pop()
        restored = skipped = 0
        stuck = []
        for move in run["moves"]:
            source, back = Path(move["to"]), Path(move["from"])
            if (source.is_file() and not back.exists() and source.parent.parent == self.folder
                    and back.parent == self.folder):
                try:
                    source.rename(back)
                except OSError:  # open in another program: keep it for another try
                    stuck.append(move)
                    skipped += 1
                    continue
                restored += 1
            else:
                skipped += 1
        for folder in run.get("created", []):
            path = self.folder / folder
            if path.is_dir() and not any(path.iterdir()):
                path.rmdir()
        if stuck:
            runs.append({"moves": stuck, "created": run.get("created", [])})
        (self.folder / MANIFEST).write_text(json.dumps(runs, indent=2), encoding="utf-8")
        said = f"Put back {restored} files."
        if skipped:
            said += f" {skipped} could not be put back because they moved or something is in their place."
        return {"restored": restored, "skipped": skipped, "say": said, "verified": skipped == 0}
