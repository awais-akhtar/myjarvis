"""Things a person keeps track of: water, sleep, weight, mood, notes, contacts, bills, warranties, loans, checklists.

One small JSON file in the data directory holds every list, written atomically. Each list is described once in a
table and its "add" and "find" tools are made from that description, so a new list is a few lines, not a new class.
Everything stays on this computer. Text that looks like a password or card number is refused.
"""

from __future__ import annotations

import calendar
import functools
import json
import os
import re
import tempfile
import threading
import time
from datetime import date, datetime, timedelta
from pathlib import Path

from .base import Tool
from .clipboard_history import looks_secret
from .daily_common import fmt, looks_private, money, no, num, parse_date, plural, reply, units

S = "string"
MAX_PER_LIST, MAX_TEXT, SHOWN, MAX_SPAN, MAX_ITEMS, EXPIRED_SHOWN_DAYS = 5000, 300, 5, 36500, 50, 90
RETRIES, RETRY_PAUSE = 5, 0.05
PERIODS = {
    "weekly": 52 / 12,
    "week": 52 / 12,
    "monthly": 1.0,
    "month": 1.0,
    "yearly": 1 / 12,
    "year": 1 / 12,
    "annual": 1 / 12,
    "annually": 1 / 12,
}


_LOCKS: dict[str, threading.Lock] = {}


class Ledger:
    """Named lists of small records, kept in one file."""

    def __init__(self, path: Path):
        self.path = Path(path)
        # one lock per file, so two ledgers opened on the same folder cannot overwrite each other's saves
        self._lock = _LOCKS.setdefault(str(self.path.resolve()), threading.Lock())
        self.notice = ""

    def _load(self) -> dict:
        """The saved lists. A file that cannot be understood is set aside, never overwritten."""
        text = None
        for attempt in range(RETRIES):
            try:
                text = self.path.read_text(encoding="utf-8")
                break
            except FileNotFoundError:
                return {}
            except UnicodeDecodeError:
                self._set_aside()
                return {}
            except OSError as error:  # another program has it open for a moment
                if attempt == RETRIES - 1:
                    raise ValueError("I could not read your saved lists right now, so I changed nothing") from error
                time.sleep(RETRY_PAUSE)
        if not text.strip():
            return {}
        try:
            data = json.loads(text)
        except ValueError:
            data = None
        if not isinstance(data, dict):
            self._set_aside()
            return {}
        return data

    def _set_aside(self) -> None:
        """Keeps a damaged file under another name, so a fresh start cannot destroy what was in it."""
        stamp = datetime.now().strftime("%Y%m%d-%H%M%S")
        for n in range(100):
            kept = self.path.with_name(f"{self.path.stem}.corrupt-{stamp}{'' if n == 0 else f'-{n}'}.json")
            if not kept.exists():
                break
        try:
            os.replace(self.path, kept)
        except OSError as error:
            raise ValueError("Your saved lists look damaged and I cannot set them aside; I changed nothing") from error
        self.notice = f"Your saved lists were damaged, so I kept the old file as {kept.name} and started a new one."

    def take_notice(self) -> str:
        """The one-off warning about a damaged file, said once."""
        said, self.notice = self.notice, ""
        return said

    def _save(self, data: dict) -> None:
        self.path.parent.mkdir(parents=True, exist_ok=True)
        handle, name = tempfile.mkstemp(dir=self.path.parent, prefix=f".{self.path.stem}-", suffix=".tmp")
        try:
            with os.fdopen(handle, "w", encoding="utf-8") as out:
                out.write(json.dumps(data, ensure_ascii=False, indent=1))
            for attempt in range(RETRIES):
                try:
                    os.replace(name, self.path)
                    return
                except PermissionError as error:  # a backup or sync program is looking at the file
                    if attempt == RETRIES - 1:
                        raise ValueError("I could not save that right now, so nothing changed") from error
                    time.sleep(RETRY_PAUSE)
        finally:
            if os.path.exists(name):
                os.remove(name)

    def add(self, series: str, entry: dict, at: datetime) -> dict:
        with self._lock:
            data = self._load()
            rows = data.get(series)
            if not isinstance(rows, list):
                rows = data[series] = []
            record = {"at": at.isoformat(timespec="seconds"), **entry}
            rows.append(record)
            del rows[:-MAX_PER_LIST]
            self._save(data)
        return record

    def rows(self, series: str) -> list[dict]:
        with self._lock:
            found = self._load().get(series, [])
        return [r for r in found if isinstance(r, dict)] if isinstance(found, list) else []

    def update(self, series: str, index: int, changes: dict) -> None:
        with self._lock:
            data = self._load()
            data[series][index].update(changes)
            self._save(data)

    def replace(self, series: str, rows: list[dict]) -> None:
        with self._lock:
            data = self._load()
            data[series] = rows
            self._save(data)


def _when(row: dict) -> datetime:
    return datetime.fromisoformat(row["at"])


def _clean(text: str, name: str = "that") -> str:
    said = re.sub(r"\s+", " ", str(text or "")).strip()[:MAX_TEXT]
    said = said.encode("utf-8", "replace").decode("utf-8")  # a lone surrogate cannot be saved
    if name == "url" and re.fullmatch(r"(?:https?://|www\.)\S+", said, re.I):
        # a long web address is not a password, but one carrying a key still is
        secret = looks_private(said, cards=False) or re.search(r"\bsk-[A-Za-z0-9_-]{8,}|\bAKIA[0-9A-Z]{12,}", said)
    elif name in ("phone", "email"):
        # a phone number or an address is long and mixed but not secret; a +44 or 0044 number is never a card
        secret = looks_private(said, cards=name == "phone" and not re.match(r"\s*(?:\+|00)", said))
    else:
        secret = looks_secret(said) or looks_private(said)
    if secret:
        raise ValueError(f"{name} looks like a password or a card number, so I will not store it")
    return said


# name: (fields, one-line template, what the list is for)
KINDS = {
    "note": (("text",), "{text}", "a quick note"),
    "contact": (("name", "phone", "email", "detail"), "{name}: {phone} {email} {detail}", "a contact's details"),
    "birthday": (("name", "date"), "{name}, {date}", "a birthday or anniversary"),
    "subscription": (("name", "amount", "period"), "{name}, {amount} {period}", "a subscription"),
    "bill": (("name", "amount", "due_day"), "{name}, {amount}, due on day {due_day} of the month", "a bill"),
    "warranty": (("item", "expires"), "{item}, covered until {expires}", "a warranty"),
    "inventory": (("item", "place", "quantity"), "{quantity} {item} in {place}", "something kept at home"),
    "bookmark": (("name", "url"), "{name}: {url}", "a web address"),
    "gratitude": (("text",), "{text}", "something to be grateful for"),
    "car": (("text", "odometer"), "{text} {odometer}", "a car service or fuel entry"),
    "lend": (("who", "what", "direction"), "{what} {direction} {who}", "something lent or borrowed"),
}
PLURALS = {
    "note": "quick notes",
    "contact": "contacts",
    "birthday": "birthdays and anniversaries",
    "subscription": "subscriptions",
    "bill": "bills",
    "warranty": "warranties",
    "inventory": "things kept at home",
    "bookmark": "web addresses",
    "gratitude": "things you are grateful for",
    "car": "car service and fuel entries",
    "lend": "things lent or borrowed",
}
# the fields a list cannot do without; every other list needs only its first field
NEEDED = {
    "birthday": ("name", "date"),
    "subscription": ("name", "amount"),
    "bill": ("name", "amount", "due_day"),
    "warranty": ("item", "expires"),
}
# the biggest sensible amount of each logged number
LIMITS = {
    "water": 10_000, "sleep": 24, "weight": 700, "steps": 200_000, "mood": 10, "calorie": 20_000, "exercise": 1440,
}
STOP_WORDS = {
    "the", "my", "a", "an", "of", "for", "on", "in", "to", "and", "with", "that", "it", "i", "returned", "return",
    "back", "gave", "give", "given", "handed", "got",
}
# series, label, unit, how to summarise, the default amount
NUMBERS = {
    "water": ("water", "ml", "today", 250),
    "sleep": ("sleep", "hours", "average", None),
    "weight": ("weight", "kg", "trend", None),
    "steps": ("steps", "steps", "week", None),
    "mood": ("mood", "out of 10", "average", None),
    "calorie": ("calories", "kcal", "today", None),
    "exercise": ("exercise", "minutes", "week", None),
}
SUMMARY_NAMES = {
    "water": "water_today",
    "sleep": "sleep_average",
    "weight": "weight_trend",
    "steps": "steps_week",
    "mood": "mood_summary",
    "calorie": "calorie_today",
    "exercise": "exercise_week",
}


def _list_name(kind: str) -> str | None:
    """"notes", "Note", "warranties" and "plants" all name a list; None when it is not one."""
    said = re.sub(r"[^a-z]", "", str(kind).lower())
    known = KINDS.keys() | NUMBERS.keys() | {"plant", "medication", "checklist"}
    for candidate in (said, said[:-1], said[:-3] + "y"):
        if candidate in known:
            return candidate
    return None


class TrackerSkills:
    ACTIONS = {"remove_entry"}

    def __init__(self, data_dir, now=datetime.now):
        self.ledger, self._now = Ledger(Path(data_dir) / "daily_ledger.json"), now

    def _today(self) -> date:
        return self._now().date()

    # ---- numbers kept over time
    def log_number(self, kind: str, value: str, note: str = ""):
        label, unit, _, default = NUMBERS[kind]
        amount = num(value if str(value).strip() else default, f"the {label}") if (value or default) else None
        if amount is None:
            raise ValueError(f"I need the {label}")
        if amount < 0 or amount > LIMITS[kind] or (kind == "mood" and amount < 1):
            raise ValueError(f"that {label} does not look right")
        self.ledger.add(kind, {"value": amount, "note": _clean(note)}, self._now())
        today = self._total(kind, 1)
        extra = f" That makes {fmt(today)} {unit} today." if NUMBERS[kind][2] == "today" else ""
        return reply(f"Logged {fmt(amount)} {unit} for {label}.{extra}")

    def _rows_since(self, kind: str, days: int) -> list[dict]:
        start = datetime.combine(self._today() - timedelta(days=days - 1), datetime.min.time())
        return [r for r in self.ledger.rows(kind) if _when(r) >= start]

    def _total(self, kind: str, days: int) -> float:
        return sum(r["value"] for r in self._rows_since(kind, days))

    def summarise(self, kind: str, days: str = ""):
        label, unit, style, _ = NUMBERS[kind]
        span = int(num(days)) if str(days).strip() else {"today": 1, "week": 7, "average": 7, "trend": 90}[style]
        span = max(1, min(span, MAX_SPAN))
        rows = self._rows_since(kind, span)
        if not rows:
            return reply(f"You have no {label} logged in that time.")
        values = [r["value"] for r in rows]
        if style == "trend":
            first, last = rows[0], rows[-1]
            change = last["value"] - first["value"]
            return reply(
                f"Your {label} went from {fmt(first['value'])} to {fmt(last['value'])} {unit}, a change of "
                f"{fmt(change)}, over {plural(len(rows), 'entry', 'entries')} since {_when(first):%d %B}."
            )
        if style == "average":
            return reply(
                f"Your {label} averaged {fmt(sum(values) / len(values))} {unit} "
                f"over {plural(len(values), 'entry', 'entries')} "
                + ("today." if span == 1 else f"in the last {span} days.")
            )
        word = "today" if span == 1 else f"in the last {span} days"
        what = unit if label in unit else f"{unit} of {label}"
        return reply(f"You have logged {fmt(sum(values))} {what} {word}.")

    # ---- generic lists
    def add_item(self, kind: str, **fields):
        names = KINDS[kind][0]
        entry = {n: _clean(fields.get(n, ""), n) for n in names}
        for needed in NEEDED.get(kind, names[:1]):
            if not entry[needed]:
                raise ValueError(f"I need the {needed.replace('_', ' ')}")
        if kind == "birthday":
            try:
                parsed = parse_date(entry["date"], self._today())
            except ValueError as error:
                try:  # "29 February" has no date in a year that is not a leap year
                    parsed = parse_date(entry["date"], date(2024, 1, 1))
                except ValueError:
                    raise error from None
            entry["month"], entry["day"] = parsed.month, parsed.day
            entry["date"] = f"{parsed.day} {parsed:%B}"
        elif kind == "warranty":
            entry["expires"] = parse_date(entry["expires"], self._today()).isoformat()
        elif kind == "bill":
            day = int(num(entry["due_day"], "the day of the month"))
            if not 1 <= day <= 31:
                raise ValueError("the day of the month is 1 to 31")
            entry["due_day"], entry["amount"] = str(day), money(num(entry["amount"], "the amount"))
        elif kind == "subscription":
            entry["amount"] = money(num(entry["amount"], "the amount"))
            entry["period"] = (entry["period"] or "monthly").lower()
            if entry["period"] not in PERIODS:
                raise ValueError("the period is weekly, monthly or yearly")
        elif kind == "lend":
            if not entry["what"]:
                raise ValueError("I need to know what was lent or borrowed")
            entry["direction"] = "borrowed from" if re.search(r"borrow|from", entry["direction"], re.I) else "lent to"
            entry["returned"] = ""
        self.ledger.add(kind, entry, self._now())
        return reply(f"Saved {KINDS[kind][2]}: {self._line(kind, entry)}.")

    @staticmethod
    def _line(kind: str, row: dict) -> str:
        shown = {k: row.get(k, "") for k in KINDS[kind][0]}
        if kind == "inventory" and not shown["place"]:
            return re.sub(r"\s+", " ", f"{shown['quantity']} {shown['item']}").strip()
        if kind == "warranty" and re.fullmatch(r"\d{4}-\d\d-\d\d", shown["expires"]):
            shown["expires"] = f"{date.fromisoformat(shown['expires']):%d %B %Y}"
        return re.sub(r"\s+", " ", KINDS[kind][1].format_map(shown)).strip(" ,:")

    def _search_text(self, key: str, row: dict) -> str:
        """What a person can see or say about an entry; the saved time and bookkeeping are not searched."""
        if key in KINDS:
            return " ".join([*(str(row.get(f, "")) for f in KINDS[key][0]), self._line(key, row)]).lower()
        if key == "checklist":
            return " ".join([str(row.get("name", "")), *map(str, row.get("items", []))]).lower()
        if key in NUMBERS:
            return f"{fmt(row.get('value', 0))} {row.get('note', '')}".lower()
        return " ".join(str(row.get(f, "")) for f in ("name", "dose")).lower()

    @staticmethod
    def _words(text: str) -> list[str]:
        return [w for w in re.findall(r"\w+", str(text).lower()) if w not in STOP_WORDS]

    def _matching(self, key: str, rows: list[dict], text: str) -> list[int]:
        """Positions of the entries that contain every meaningful word of text; none when there are no such words."""
        words = self._words(text)
        return [i for i, r in enumerate(rows) if words and all(w in self._search_text(key, r) for w in words)]

    def find_items(self, kind: str, query: str = ""):
        rows = self.ledger.rows(kind)
        if kind == "lend":
            rows = [r for r in rows if not r.get("returned")]
        words = self._words(query)
        hits = [rows[i] for i in self._matching(kind, rows, query)] if words else rows
        if not hits:
            return reply(
                f"I have no {kind} entries matching that." if words else f"You have no {kind} entries yet."
            )
        shown = hits[-SHOWN:][::-1]
        return reply(f"{len(hits)} found: " + "; ".join(self._line(kind, r) for r in shown) + ".")

    # ---- lists that need more than add and find
    def birthday_next(self, count: str = "3"):
        today, rows = self._today(), self.ledger.rows("birthday")
        shown = max(1, int(num(count or "3")))
        upcoming = []
        for r in rows:
            for year in (today.year, today.year + 1):
                try:
                    day = date(year, r["month"], r["day"])
                except ValueError:
                    day = date(year, r["month"], 28)
                if day >= today:
                    upcoming.append(((day - today).days, r["name"], day))
                    break
        if not upcoming:
            return reply("You have no birthdays saved.")
        top = sorted(upcoming)[:shown]
        return reply(
            "Next up: "
            + "; ".join(
                f"{n} on {d:%d %B}" + (" - today" if left == 0 else f", in {units(left, 'day')}") for left, n, d in top
            )
            + "."
        )

    def subscription_total(self):
        rows = self.ledger.rows("subscription")
        if not rows:
            return reply("You have no subscriptions saved.")
        monthly = sum(num(r["amount"]) * PERIODS[r["period"]] for r in rows)
        return reply(
            f"{plural(len(rows), 'subscription')} {'costs' if len(rows) == 1 else 'cost'} about {money(monthly)} "
            f"a month, {money(monthly * 12)} a year."
        )

    def bill_due(self, days: str = "7"):
        today, span = self._today(), max(0, min(int(num(days or "7")), MAX_SPAN))
        due = []
        for r in self.ledger.rows("bill"):
            day = int(r["due_day"])
            for offset in (0, 1):
                month = (today.month - 1 + offset) % 12 + 1
                year = today.year + ((today.month - 1 + offset) // 12)
                when = date(year, month, min(day, calendar.monthrange(year, month)[1]))  # the 31st falls on the 30th
                if today <= when <= today + timedelta(days=span):
                    due.append((when, r))
                    break
        if not due:
            return reply(f"No saved bills fall due in the next {units(span, 'day')}.")
        return reply(
            f"Due in the next {units(span, 'day')}: "
            + "; ".join(f"{r['name']} {r['amount']} on {w:%d %B}" for w, r in sorted(due, key=lambda x: x[0]))
            + "."
        )

    def warranty_expiring(self, days: str = "60"):
        today, span = self._today(), max(0, min(int(num(days or "60")), MAX_SPAN))
        soon = sorted((date.fromisoformat(r["expires"]), r["item"]) for r in self.ledger.rows("warranty"))
        recent = today - timedelta(days=EXPIRED_SHOWN_DAYS)  # one that ended long ago is not news
        soon = [(d, i) for d, i in soon if recent <= d <= today + timedelta(days=span)]
        if not soon:
            return reply(f"No warranties end in the next {units(span, 'day')}.")
        return reply("; ".join(f"{i} {'expired on' if d < today else 'ends'} {d:%d %B %Y}" for d, i in soon) + ".")

    def lend_return(self, match: str):
        rows = self.ledger.rows("lend")
        open_rows = [i for i, r in enumerate(rows) if not r.get("returned")]
        found = self._matching("lend", [rows[i] for i in open_rows], match)
        if not found:
            return reply("I found nothing lent or borrowed that matches.")
        index = open_rows[found[-1]]
        self.ledger.update("lend", index, {"returned": self._today().isoformat()})
        return reply(f"Marked as returned: {self._line('lend', rows[index])}.")

    def plant_water(self, name: str):
        plant = _clean(name).lower()
        if not plant:
            raise ValueError("I need the name of the plant")
        self.ledger.add("plant", {"name": plant}, self._now())
        return reply(f"Noted that you watered {plant} today.")

    def plant_status(self, name: str = ""):
        wanted = _clean(name).lower()
        rows = [r for r in self.ledger.rows("plant") if not wanted or wanted in r["name"]]
        if not rows:
            return reply("I have no watering recorded for that.")
        last = {}
        for r in rows:
            last[r["name"]] = _when(r)
        return reply(
            "; ".join(f"{n} was watered {units((self._now() - w).days, 'day')} ago" for n, w in sorted(last.items()))
            + "."
        )

    def medication_log(self, name: str, dose: str = ""):
        medicine, amount = _clean(name), _clean(dose)
        if not medicine:
            raise ValueError("I need the name of the medication")
        self.ledger.add("medication", {"name": medicine, "dose": amount}, self._now())
        return reply(
            f"Logged {medicine}{' ' + amount if amount else ''} at {self._now():%I:%M %p}. "
            "This is a record, not advice."
        )

    def medication_today(self):
        rows = [r for r in self.ledger.rows("medication") if _when(r).date() == self._today()]
        if not rows:
            return reply("You have logged no medication today.")
        return reply(
            "Today: "
            + "; ".join(f"{r['name']} {r['dose']} at {_when(r):%I:%M %p}".replace("  ", " ") for r in rows)
            + "."
        )

    # ---- checklists
    def checklist_make(self, name: str, items: str):
        steps = [_clean(s, "an item") for s in re.split(r",|;|\band\b|\n", str(items)) if s.strip()]
        if not steps:
            raise ValueError("I need the items, separated by commas")
        if len(steps) > MAX_ITEMS:
            raise ValueError(f"A checklist can have at most {MAX_ITEMS} items")
        key = _clean(name).lower()
        if not key:
            raise ValueError("I need a name for the checklist")
        rows = [r for r in self.ledger.rows("checklist") if r["name"] != key]
        rows.append({"at": self._now().isoformat(timespec="seconds"), "name": key, "items": steps, "done": 0})
        self.ledger.replace("checklist", rows)
        return reply(f"Made the {key} checklist with {plural(len(steps), 'item')}. First: {steps[0]}.")

    def _checklist(self, name: str):
        key = re.sub(r"\s+", " ", str(name)).strip().lower()
        for r in self.ledger.rows("checklist"):
            if r["name"] == key:
                return r
        return None

    def checklist_next(self, name: str):
        r = self._checklist(name)
        if r is None:
            return reply(f"I have no checklist called {name}.")
        if r["done"] >= len(r["items"]):
            return reply(f"The {r['name']} checklist is finished.")
        return reply(
            f"Next on {r['name']}: {r['items'][r['done']]}. That is item {r['done'] + 1} of {len(r['items'])}."
        )

    def checklist_check(self, name: str):
        r = self._checklist(name)
        if r is None:
            return reply(f"I have no checklist called {name}.")
        if r["done"] >= len(r["items"]):
            return reply(f"The {r['name']} checklist is already finished.")
        rows = self.ledger.rows("checklist")
        index = next(i for i, x in enumerate(rows) if x["name"] == r["name"])
        self.ledger.update("checklist", index, {"done": r["done"] + 1})
        nxt = r["items"][r["done"] + 1] if r["done"] + 1 < len(r["items"]) else None
        return reply(
            f"Checked off {r['items'][r['done']]}. " + (f"Next: {nxt}." if nxt else "That finishes the list.")
        )

    # ---- removing
    def remove_entry(self, kind: str, match: str):
        key = _list_name(kind)
        if key is None:
            return no(
                "I can remove from notes, contacts, birthdays, subscriptions, bills, warranties, inventory, "
                "bookmarks, gratitude, car, lend, plants, medication and checklists, or a logged number."
            )
        rows = self.ledger.rows(key)
        found = self._matching(key, rows, match)
        if not found:
            return reply(f"I found no {key} entry matching that.")
        index = found[-1]
        self.ledger.replace(key, rows[:index] + rows[index + 1 :])
        return reply(f"Removed the newest {key} entry matching that.")

    def tools(self):
        made: dict[str, Tool] = {}
        for kind, (fields, _, what) in KINDS.items():
            made[f"{kind}_add"] = Tool(
                f"Save {what}.", self._adder(kind), {f: S for f in fields}, NEEDED.get(kind, (fields[0],))
            )
            made[f"{kind}_find"] = Tool(
                f"Find or list your saved {PLURALS[kind]}; an empty query shows the latest.",
                self._finder(kind),
                {"query": S},
            )
        for kind, (label, unit, _, default) in NUMBERS.items():
            note = {"value": S, "note": S}
            made[f"{kind}_log"] = Tool(
                f"Log {label} in {unit}.", self._logger(kind), note, () if default else ("value",)
            )
            made[SUMMARY_NAMES[kind]] = Tool(f"Summarise logged {label}.", self._summariser(kind), {"days": S})
        made["birthday_next"] = Tool("The next birthdays coming up.", self.birthday_next, {"count": S})
        made["subscription_total"] = Tool("What subscriptions cost per month and year.", self.subscription_total, {})
        made["bill_due"] = Tool("Bills falling due soon.", self.bill_due, {"days": S})
        made["warranty_expiring"] = Tool("Warranties ending soon.", self.warranty_expiring, {"days": S})
        made["lend_return"] = Tool(
            "Mark something lent or borrowed as returned.", self.lend_return, {"match": S}, ("match",)
        )
        made["plant_water"] = Tool("Note that a plant was watered.", self.plant_water, {"name": S}, ("name",))
        made["plant_status"] = Tool("When plants were last watered.", self.plant_status, {"name": S})
        made["medication_log"] = Tool(
            "Record that medication was taken; not advice.", self.medication_log, {"name": S, "dose": S}, ("name",)
        )
        made["medication_today"] = Tool("Medication logged today.", self.medication_today, {})
        made["checklist_make"] = Tool(
            "Make a checklist from items.", self.checklist_make, {"name": S, "items": S}, ("name", "items")
        )
        made["checklist_next"] = Tool("The next item on a checklist.", self.checklist_next, {"name": S}, ("name",))
        made["checklist_check"] = Tool(
            "Tick off the current checklist item.", self.checklist_check, {"name": S}, ("name",)
        )
        made["remove_entry"] = Tool(
            "Remove the newest saved entry that matches; asks first.",
            self.remove_entry,
            {"kind": S, "match": S},
            ("kind", "match"),
            True,
        )
        for tool in made.values():
            tool.function = self._careful(tool.function)
        return made

    def _careful(self, function):
        """Damaged saved data is a spoken error, and a damaged file that was set aside is mentioned once."""

        @functools.wraps(function)
        def run(*args, **kwargs):
            try:
                answer = function(*args, **kwargs)
            except (KeyError, IndexError, TypeError, AttributeError, OverflowError) as error:
                raise ValueError("Something in your saved data is damaged, so I could not do that") from error
            if notice := self.ledger.take_notice():
                answer = {**answer, "say": f"{answer['say']} {notice}"}
            return answer

        return run

    def _adder(self, kind):
        return lambda **fields: self.add_item(kind, **fields)

    def _finder(self, kind):
        return lambda query="": self.find_items(kind, query)

    def _logger(self, kind):
        return lambda value="", note="": self.log_number(kind, value, note)

    def _summariser(self, kind):
        return lambda days="": self.summarise(kind, days)
