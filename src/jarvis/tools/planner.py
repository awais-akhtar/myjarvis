"""Personal planner: tasks and a local calendar kept as one JSON file in the data directory.

Local-first by design: there is no account sign-in. A phone, Google or Outlook calendar is brought in by
importing its .ics export, and the local calendar is written back out the same way. Items with a due time
register a reminder in the existing reminder store (``add_reminder``/``cancel_reminder``) so the reminder
loop already running in the app delivers them; this module schedules nothing itself. Times are naive local
datetimes, converted to aware ones only when a reminder is registered.
"""
import json
from datetime import datetime, timedelta
from pathlib import Path

from .planner_dates import parse_clock, parse_day, parse_minutes, parse_when
from .planner_ics import MAX_BYTES, occurrences, parse_ics, write_ics

EVENT_LEAD_MINUTES = 10
MAX_ITEMS = 5000
PRIORITIES = {"high": 1, "normal": 2, "low": 3}


class Planner:
    def __init__(self, data_dir: Path, reminders=None, clock=datetime.now):
        self.dir, self._reminders, self._clock = Path(data_dir), reminders, clock
        self._file = self.dir / "planner.json"

    # ---- storage -------------------------------------------------------------------------------------------
    def _load(self) -> dict:
        try:
            return json.loads(self._file.read_text("utf-8"))
        except FileNotFoundError:
            return {"next": 1, "tasks": [], "events": []}
        except (OSError, ValueError):  # carrying on empty would overwrite every task at the next save
            raise ValueError(f"I cannot read {self._file}, so I left it untouched") from None

    def _save(self, data: dict):
        self.dir.mkdir(parents=True, exist_ok=True)
        temporary = self._file.with_suffix(".tmp")
        temporary.write_text(json.dumps(data, indent=1), "utf-8")
        temporary.replace(self._file)

    def _remind(self, text: str, due: datetime) -> int | None:
        if self._reminders is None or due <= self._clock():
            return None
        return self._reminders.add_reminder(text, due.astimezone())

    def _unremind(self, item: dict):
        if self._reminders is not None and item.get("reminder"):
            self._reminders.cancel_reminder(item["reminder"])

    @staticmethod
    def _find(items: list[dict], words: str, key: str = "title") -> dict:
        wanted = words.lower().strip()
        if not wanted:
            raise ValueError("Say which one")
        exact = [i for i in items if i[key].lower() == wanted]
        hits = exact or [i for i in items if wanted in i[key].lower()]
        if not hits:
            raise ValueError(f"I found nothing called {words}")
        if len(hits) > 1:
            raise ValueError("That matches " + ", ".join(i[key] for i in hits[:3]) + "; be more specific")
        return hits[0]

    # ---- tasks ---------------------------------------------------------------------------------------------
    def add_task(self, title: str, due: str = "", priority: str = "normal"):
        title = title.strip()[:200]
        if not title or priority not in PRIORITIES:
            raise ValueError("A task needs a title; priority is high, normal or low")
        data, when = self._load(), None
        if due.strip():
            when = parse_when(due, self._clock(), parse_clock("9 am"))
            if when is None:
                raise ValueError(f"I could not read the due date {due!r}")
        if len(data["tasks"]) >= MAX_ITEMS:
            raise ValueError("Too many tasks; delete some first")
        task = {"id": data["next"], "title": title, "priority": PRIORITIES[priority], "done": False,
                "due": when.isoformat() if when else ""}
        data["next"] += 1
        if when:
            task["reminder"] = self._remind(f"Task due: {title}", when)
        data["tasks"].append(task)
        self._save(data)
        suffix = f", due {when:%A %d %B %H:%M}" if when else ""
        return {"say": f"Task added: {title}{suffix}.", "id": task["id"], "verified": True}

    def list_tasks(self):
        tasks = sorted((t for t in self._load()["tasks"] if not t["done"]),
                       key=lambda t: (t["priority"], t["due"] or "9999"))
        lines = [f"{t['title']}" + (f" (due {datetime.fromisoformat(t['due']):%a %d %b})" if t["due"] else "")
                 + (" [high]" if t["priority"] == 1 else "") for t in tasks]
        say = f"You have {len(lines)} open tasks: " + "; ".join(lines[:10]) if lines else "You have no open tasks."
        return {"count": len(lines), "say": say, "verified": True}

    def complete_task(self, title: str):
        data = self._load()
        task = self._find([t for t in data["tasks"] if not t["done"]], title)
        task["done"] = True
        self._unremind(task)
        self._save(data)
        return {"say": f"Marked {task['title']} done.", "verified": True}

    def delete_task(self, title: str):
        data = self._load()
        task = self._find(data["tasks"], title)
        self._unremind(task)
        data["tasks"].remove(task)
        self._save(data)
        return {"say": f"Deleted task {task['title']}.", "verified": True}

    def prioritise_task(self, title: str, priority: str):
        if priority not in PRIORITIES:
            raise ValueError("Priority is high, normal or low")
        data = self._load()
        task = self._find([t for t in data["tasks"] if not t["done"]], title)
        task["priority"] = PRIORITIES[priority]
        self._save(data)
        return {"say": f"{task['title']} is now {priority} priority.", "verified": True}

    # ---- events --------------------------------------------------------------------------------------------
    def _between(self, data: dict, lo: datetime, hi: datetime) -> list[tuple[datetime, dict]]:
        """Events (with recurrences expanded) that overlap [lo, hi), soonest first."""
        found = []
        for event in data["events"]:
            span = timedelta(minutes=event["minutes"])
            for start in occurrences(event, lo - span, hi):
                if start + span > lo:
                    found.append((start, event))
        return sorted(found, key=lambda pair: pair[0])

    def add_event(self, title: str, when: str, minutes: int = 0, place: str = ""):
        title, now = title.strip()[:200], self._clock()
        start = parse_when(when, now)
        if not title or start is None or parse_day(when, now.date()) is None and parse_clock(when) is None:
            raise ValueError("An event needs a title and a day and time, like friday at 3 pm")
        length = minutes or parse_minutes(when)
        if not 1 <= length <= 24 * 60:
            raise ValueError("An event lasts from one minute to a day")
        data = self._load()
        if len(data["events"]) >= MAX_ITEMS:
            raise ValueError("Too many events")
        clashes = [e["title"] for _, e in self._between(data, start, start + timedelta(minutes=length))]
        event = {"id": data["next"], "title": title, "start": start.isoformat(), "minutes": length,
                 "place": place.strip()[:200]}
        data["next"] += 1
        event["reminder"] = self._remind(f"{title} at {start:%H:%M}", start - timedelta(minutes=EVENT_LEAD_MINUTES))
        data["events"].append(event)
        self._save(data)
        warning = f" Warning: this overlaps {', '.join(clashes[:3])}." if clashes else ""
        return {"say": f"Added {title} on {start:%A %d %B} at {start:%H:%M} for {length} minutes.{warning}",
                "overlaps": clashes, "id": event["id"], "verified": True}

    def delete_event(self, title: str):
        data = self._load()
        event = self._find(data["events"], title)
        self._unremind(event)
        data["events"].remove(event)
        self._save(data)
        return {"say": f"Deleted {event['title']} from the calendar.", "verified": True}

    @staticmethod
    def _describe(start: datetime, event: dict) -> str:
        where = f" at {event['place']}" if event.get("place") else ""
        return f"{start:%H:%M} {event['title']}{where}"

    def agenda(self, day: str = "today", at: str = ""):
        """What is on ``day``; with ``at`` (a clock time) say whether that slot is free."""
        now = self._clock()
        date = parse_day(day, now.date())
        if date is None:
            raise ValueError(f"I could not read the day {day!r}")
        if at.strip():
            clock = parse_clock(at)
            if clock is None:
                raise ValueError(f"I could not read the time {at!r}")
            start = datetime.combine(date, clock)
            clashes = self._between(self._load(), start, start + timedelta(minutes=parse_minutes(at, 30)))
            say = ("You are free then." if not clashes else
                   "You are busy: " + "; ".join(self._describe(s, e) for s, e in clashes[:3]) + ".")
            return {"free": not clashes, "say": say, "verified": True}
        midnight = datetime.combine(date, datetime.min.time())
        rows = self._between(self._load(), midnight, midnight + timedelta(days=1))
        label = f"{date:%A %d %B}"
        say = (f"On {label}: " + "; ".join(self._describe(s, e) for s, e in rows) + ".") if rows else \
            f"Nothing is scheduled on {label}."
        return {"count": len(rows), "say": say, "verified": True}

    def next_event(self):
        now = self._clock()
        rows = [r for r in self._between(self._load(), now, now + timedelta(days=60)) if r[0] >= now]
        if not rows:
            return {"say": "Nothing is coming up in the next two months.", "verified": True}
        start, event = rows[0]
        return {"title": event["title"], "say": f"Next: {event['title']} {start:%A %d %B} at {start:%H:%M}"
                       + (f", {event['place']}" if event.get("place") else "") + ".", "verified": True}

    def week_summary(self):
        """A rule-based digest of the next seven days: counts and the next three items."""
        now, data = self._clock(), self._load()
        end = now + timedelta(days=7)
        events = [r for r in self._between(data, now, end) if r[0] >= now]
        open_tasks = [t for t in data["tasks"] if not t["done"]]
        due = [t for t in open_tasks if t["due"] and datetime.fromisoformat(t["due"]) <= end]
        overdue = [t for t in due if datetime.fromisoformat(t["due"]) < now]
        items = [(s, e["title"]) for s, e in events] + [(datetime.fromisoformat(t["due"]), "task " + t["title"])
                                                         for t in due if t not in overdue]
        items.sort()
        nxt = "; ".join(f"{s:%a %H:%M} {name}" for s, name in items[:3]) or "nothing"
        say = (f"This week: {len(events)} events, {len(due)} tasks due ({len(overdue)} overdue), "
               f"{len(open_tasks)} open in total. Next: {nxt}.")
        return {"events": len(events), "tasks_due": len(due), "say": say, "verified": True}

    # ---- .ics ----------------------------------------------------------------------------------------------
    def import_ics(self, path: str):
        """Merge events from an .ics file the user names; duplicates (same title and start) are skipped."""
        source = Path(path.strip().strip('"')).expanduser()
        if source.suffix.lower() != ".ics" or not source.is_file():
            raise ValueError("Give the path of an existing .ics file")
        if source.stat().st_size > MAX_BYTES:
            raise ValueError("That calendar file is too large")
        incoming = parse_ics(source.read_text("utf-8", errors="replace"))
        data, now = self._load(), self._clock()
        known = {(e["title"], e["start"]) for e in data["events"]}
        added = 0
        for event in incoming:
            if (event["title"], event["start"]) in known or len(data["events"]) >= MAX_ITEMS:
                continue
            event["id"], data["next"] = data["next"], data["next"] + 1
            start = datetime.fromisoformat(event["start"])
            if "rrule" not in event and start - timedelta(minutes=EVENT_LEAD_MINUTES) > now:
                event["reminder"] = self._remind(f"{event['title']} at {start:%H:%M}",
                                                 start - timedelta(minutes=EVENT_LEAD_MINUTES))
            data["events"].append(event)
            known.add((event["title"], event["start"]))
            added += 1
        self._save(data)
        return {"added": added, "say": f"Imported {added} of {len(incoming)} events from {source.name}.",
                "verified": True}

    def export_ics(self, path: str = ""):
        """Write the calendar as .ics, to the data directory unless the user names a .ics path."""
        target = Path(path.strip().strip('"')).expanduser() if path.strip() else self.dir / "calendar.ics"
        if target.suffix.lower() != ".ics":
            raise ValueError("The export file must end in .ics")
        data = self._load()
        if (target.exists() and target != self.dir / "calendar.ics"
                and b"PRODID:-//Jarvis//" not in target.read_bytes()[:500]):
            raise ValueError(f"{target.name} already holds another calendar; choose a new file name")
        target.parent.mkdir(parents=True, exist_ok=True)
        target.write_text(write_ics(data["events"]), "utf-8", newline="")
        return {"count": len(data["events"]), "path": str(target), "verified": True,
                "say": f"Exported {len(data['events'])} events to {target}."}
