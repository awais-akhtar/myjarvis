"""Everyday life skills kept on this computer: stopwatch, pomodoro, habits, expenses, countdowns, journal,
shopping list and saved snippets.

Each skill keeps one small JSON file in the data directory, written atomically. Stopwatch and pomodoro state is
held in memory, like the timers they use. Nothing is sent anywhere. Snippets that look like a password or a
payment card number are refused.
"""
import json
import os
import re
import threading
from datetime import date, datetime, timedelta
from decimal import Decimal, InvalidOperation
from functools import wraps
from pathlib import Path

from .base import Tool
from .clipboard_history import _luhn, looks_secret
from .planner_dates import parse_day

WORK_MINUTES, BREAK_MINUTES, MAX_CYCLES = 25, 5, 8
MAX_ENTRIES = 20000
MAX_TEXT = 2000
PERIODS = {"today": "today", "day": "today", "week": "this week", "month": "this month", "all": "in total"}
_MONTHS = {name: number for number, name in enumerate(
    ["january", "february", "march", "april", "may", "june", "july", "august", "september", "october",
     "november", "december"], 1)}
_SECRET_WORDS = re.compile(
    r"\b(?:pass ?words?|pass ?codes?|passphrase|passwd|pwd|pin|cvv|cvc|otp|secret|token|api ?key|private key)\b",
    re.I)
_DIGIT_RUN = re.compile(r"\d(?:[ -]?\d){12,}")


def _reply(say: str, verified: bool = True) -> dict:
    return {"say": say, "verified": verified}


def _no(say: str) -> dict:
    return _reply(say, False)


def _clean(text: str, limit: int = 200) -> str:
    return " ".join(str(text).split())[:limit]


def _locked(method):
    """One load-change-save at a time."""
    @wraps(method)
    def run(self, *args, **kwargs):
        with self._lock:
            return method(self, *args, **kwargs)
    return run


def _span(seconds: float) -> str:
    total = int(round(seconds * 10))
    minutes, tenths = divmod(total, 600)
    hours, minutes = divmod(minutes, 60)
    text = f"{tenths / 10:.1f} seconds"
    if minutes or hours:
        text = f"{minutes} min {text}"
    return f"{hours} h {text}" if hours else text


def _money(cents: int) -> str:
    return f"{cents // 100:,}" + (f".{cents % 100:02d}" if cents % 100 else "")


def parse_date(text: str, today: date) -> date | None:
    """2027-03-10, 10 march [2027], march 10th [2027], tomorrow, friday or "in 5 days"."""
    text = _clean(text).lower().strip(" .?!").replace(",", "").replace(" of ", " ")
    text = re.sub(r"^(?:on |the )+", "", text)
    named = re.fullmatch(r"(\d{1,2})(?:st|nd|rd|th)? ([a-z]+)(?: (\d{4}))?", text)
    if named:
        day, month, year = named[1], named[2], named[3]
    elif named := re.fullmatch(r"([a-z]+) (\d{1,2})(?:st|nd|rd|th)?(?: (\d{4}))?", text):
        month, day, year = named[1], named[2], named[3]
    else:
        return parse_day(text, today)
    if month not in _MONTHS:
        return None
    try:
        found = date(int(year) if year else today.year, _MONTHS[month], int(day))
        if not year and found < today:
            found = found.replace(year=today.year + 1)
    except ValueError:
        return None
    return found


def is_sensitive(name: str, text: str) -> bool:
    """A password, key or card number, by its name or by its shape."""
    if _SECRET_WORDS.search(name) or _SECRET_WORDS.search(text) or looks_secret(text):
        return True
    if any(looks_secret(word) for word in text.split()):
        return True
    for run in _DIGIT_RUN.findall(text):
        digits = re.sub(r"\D", "", run)
        # A card number may sit beside an expiry date or other digits, so look at every card-sized window.
        if len(digits) <= 19:
            if _luhn(digits):
                return True
        elif any(_luhn(digits[i:i + 16]) for i in range(len(digits) - 15)):
            return True
    return False


class LifeSkills:
    #: tools that change something and so belong to the agent's action set
    ACTIONS = {"stopwatch_start", "stopwatch_lap", "stopwatch_stop", "stopwatch_reset", "pomodoro_start",
               "pomodoro_stop", "habit_add", "habit_done", "habit_delete", "expense_add", "expense_delete_last",
               "expense_clear", "countdown_save", "countdown_delete", "journal_add", "shopping_add",
               "shopping_remove", "shopping_clear", "snippet_save", "snippet_copy", "snippet_delete"}

    def __init__(self, data_dir, timers=None, clipboard_set=None, clock=datetime.now):
        self.dir, self._timers, self._set_clipboard, self._clock = Path(data_dir), timers, clipboard_set, clock
        self._lock = threading.RLock()
        self._watch_start, self._watch_total, self._laps = None, timedelta(), []
        self._pomodoro: list[int] = []
        self._pomodoro_end = None

    # ---- storage -------------------------------------------------------------------------------------------
    def _load(self, name: str, default):
        path = self.dir / f"{name}.json"
        try:
            data = json.loads(path.read_text("utf-8"))
            if isinstance(data, type(default)):
                return data
        except FileNotFoundError:
            return default
        except ValueError:
            pass
        os.replace(path, path.with_suffix(".bad"))  # keep a damaged file instead of overwriting it
        return default

    def _save(self, name: str, data):
        self.dir.mkdir(parents=True, exist_ok=True)
        path = self.dir / f"{name}.json"
        temporary = path.with_suffix(".tmp")
        temporary.write_text(json.dumps(data, indent=1), "utf-8")
        os.replace(temporary, path)

    # ---- stopwatch -----------------------------------------------------------------------------------------
    def _elapsed(self) -> timedelta:
        running = self._clock() - self._watch_start if self._watch_start else timedelta()
        return self._watch_total + running

    @_locked
    def stopwatch_start(self):
        if self._watch_start:
            return _no("The stopwatch is already running.")
        resumed = bool(self._watch_total)
        self._watch_start = self._clock()
        return _reply("Stopwatch resumed." if resumed else "Stopwatch started.")

    @_locked
    def stopwatch_lap(self):
        if not self._watch_start:
            return _no("The stopwatch is not running.")
        total = self._elapsed()
        lap = total - sum(self._laps, timedelta())
        self._laps.append(lap)
        return _reply(f"Lap {len(self._laps)}: {_span(lap.total_seconds())}, total {_span(total.total_seconds())}.")

    @_locked
    def stopwatch_status(self):
        if not self._watch_start and not self._watch_total:
            return _reply("The stopwatch is not running.")
        laps = "".join(f" Lap {n}: {_span(lap.total_seconds())}." for n, lap in enumerate(self._laps[-10:],
                       max(1, len(self._laps) - 9)))
        state = "running" if self._watch_start else "stopped"
        return _reply(f"Stopwatch {state} at {_span(self._elapsed().total_seconds())}.{laps}")

    @_locked
    def stopwatch_stop(self):
        if not self._watch_start:
            return _no("The stopwatch is not running.")
        self._watch_total, self._watch_start = self._elapsed(), None
        return _reply(f"Stopwatch stopped at {_span(self._watch_total.total_seconds())}.")

    @_locked
    def stopwatch_reset(self):
        self._watch_start, self._watch_total, self._laps = None, timedelta(), []
        return _reply("Stopwatch reset.")

    # ---- pomodoro ------------------------------------------------------------------------------------------
    @_locked
    def pomodoro_start(self, cycles: int = 4):
        if self._timers is None:
            return _no("Timers are not available.")
        if not 1 <= cycles <= MAX_CYCLES:
            return _no(f"Choose from 1 to {MAX_CYCLES} pomodoro cycles.")
        if self._pomodoro_end and self._clock() < self._pomodoro_end:
            return _no("A pomodoro is already running; say 'stop pomodoro' first.")
        plan, minute = [], 0
        for number in range(1, cycles + 1):
            minute += WORK_MINUTES
            last = number == cycles
            plan.append((minute, f"Pomodoro {number} of {cycles} done. "
                         + ("All cycles finished." if last else f"Take a {BREAK_MINUTES} minute break.")))
            if not last:
                minute += BREAK_MINUTES
                plan.append((minute, f"Break over. Start pomodoro {number + 1} of {cycles}."))
        numbers = []
        try:
            for minutes, label in plan:
                numbers.append(self._timers.set_timer(minutes * 60, label)["number"])
        except ValueError as error:
            for number in numbers:
                self._timers.cancel_timer(number)
            return _no(f"I could not start the pomodoro. {error}")
        self._pomodoro, self._pomodoro_end = numbers, self._clock() + timedelta(minutes=minute)
        return _reply(f"Pomodoro started: {cycles} cycles of {WORK_MINUTES} minutes work and {BREAK_MINUTES} "
                      f"minutes break, ending at {self._pomodoro_end:%H:%M}. It rings while Jarvis is running.")

    @_locked
    def pomodoro_stop(self):
        if not self._pomodoro_end or self._clock() >= self._pomodoro_end:
            return _reply("No pomodoro is running.")
        for number in self._pomodoro:
            self._timers.cancel_timer(number)  # one that already rang is simply not there
        self._pomodoro, self._pomodoro_end = [], None
        return _reply("Pomodoro stopped.")

    # ---- habits --------------------------------------------------------------------------------------------
    def _streak(self, days: list[str]) -> int:
        """Consecutive days ending today, or yesterday while today is still open."""
        done, day = set(days), self._clock().date()
        if day.isoformat() not in done:
            day -= timedelta(days=1)
        count = 0
        while day.isoformat() in done:
            count, day = count + 1, day - timedelta(days=1)
        return count

    @_locked
    def habit_add(self, name: str):
        name = _clean(name, 80).lower()
        habits = self._load("habits", {})
        if not name:
            return _no("Say the name of the habit.")
        if name in habits:
            return _no(f"You already track {name}.")
        habits[name] = []
        self._save("habits", habits)
        return _reply(f"Now tracking the habit {name}.")

    @_locked
    def habit_done(self, name: str):
        name = _clean(name, 80).lower()
        habits = self._load("habits", {})
        if name not in habits:
            return _no(f"You have no habit called {name}. Say 'add habit {name}' first.")
        today = self._clock().date().isoformat()
        if today not in habits[name]:
            habits[name].append(today)
            self._save("habits", habits)
        return _reply(f"Marked {name} done today. Streak: {self._streak(habits[name])} days.")

    @_locked
    def habit_list(self):
        habits = self._load("habits", {})
        if not habits:
            return _reply("You are not tracking any habits.")
        today = self._clock().date().isoformat()
        rows = [f"{name}: streak {self._streak(days)}" + (", done today" if today in days else ", not done today")
                for name, days in habits.items()]
        return _reply("; ".join(rows) + ".")

    @_locked
    def habit_delete(self, name: str):
        name = _clean(name, 80).lower()
        habits = self._load("habits", {})
        if habits.pop(name, None) is None:
            return _no(f"You have no habit called {name}.")
        self._save("habits", habits)
        return _reply(f"Deleted the habit {name}.")

    # ---- expenses ------------------------------------------------------------------------------------------
    @_locked
    def expense_add(self, amount: str, category: str = "general"):
        try:
            value = Decimal(str(amount).replace(",", "").strip())
        except InvalidOperation:
            return _no("Give the amount as a number.")
        if not value.is_finite() or not 0 < value <= 1_000_000_000 or value != value.quantize(Decimal("0.01")):
            return _no("Give a positive amount with at most two decimals.")
        category = _clean(category, 60).lower() or "general"
        rows = self._load("expenses", [])
        if len(rows) >= MAX_ENTRIES:
            return _no("The expense list is full.")
        cents = int(value * 100)
        rows.append({"cents": cents, "category": category, "at": self._clock().isoformat()})
        self._save("expenses", rows)
        return _reply(f"Added {_money(cents)} for {category}.")

    @_locked
    def expense_total(self, period: str = "today", category: str = ""):
        period, category = period.lower().strip(), _clean(category, 60).lower()
        if period not in PERIODS:
            return _no("Ask for today, week, month or all.")
        today = self._clock().date()
        since = {"week": today - timedelta(days=today.weekday()), "month": today.replace(day=1),
                 "all": date.min}.get(period, today)
        rows = [r for r in self._load("expenses", [])
                if since <= datetime.fromisoformat(r["at"]).date() <= today
                and (not category or r["category"] == category)]
        what = f" on {category}" if category else ""
        if not rows:
            return _reply(f"No expenses recorded{what} {PERIODS[period]}.")
        sums: dict[str, int] = {}
        for row in rows:
            sums[row["category"]] = sums.get(row["category"], 0) + row["cents"]
        split = "" if category else " (" + ", ".join(
            f"{name} {_money(c)}" for name, c in sorted(sums.items(), key=lambda item: -item[1])) + ")"
        return _reply(f"You spent {_money(sum(sums.values()))}{what} {PERIODS[period]}{split}.")

    @_locked
    def expense_delete_last(self):
        rows = self._load("expenses", [])
        if not rows:
            return _no("There are no expenses to delete.")
        last = rows.pop()
        self._save("expenses", rows)
        return _reply(f"Deleted the expense of {_money(last['cents'])} for {last['category']}.")

    @_locked
    def expense_clear(self):
        self._save("expenses", [])
        return _reply("All expenses cleared.")

    # ---- countdowns ----------------------------------------------------------------------------------------
    @_locked
    def countdown_save(self, name: str, date: str):
        name = _clean(name, 80).lower()
        day = parse_date(date, self._clock().date())
        if not name or day is None:
            return _no("Give a name and a date, like 'save countdown Eid on 10 March 2027'.")
        events = self._load("countdowns", {})
        events[name] = day.isoformat()
        self._save("countdowns", events)
        return _reply(f"Saved {name} on {day:%A %d %B %Y}.")

    def _until(self, name: str, day: str) -> str:
        target = date.fromisoformat(day)
        days = (target - self._clock().date()).days
        unit = "day" if abs(days) == 1 else "days"
        if days == 0:
            return f"{name} is today."
        if days < 0:
            return f"{name} was {-days} {unit} ago, on {target:%d %B %Y}."
        return f"{days} {unit} until {name}, on {target:%A %d %B %Y}."

    @_locked
    def countdown_days(self, name: str):
        name = _clean(name, 80).lower()
        events = self._load("countdowns", {})
        key = name if name in events else re.sub(r"^(?:my|the) ", "", name)
        if key not in events:
            return _no(f"You have not saved an event called {name}. "
                       f"Say 'save countdown {name} on' and the date.")
        return _reply(self._until(key, events[key]))

    @_locked
    def countdown_list(self):
        events = sorted(self._load("countdowns", {}).items(), key=lambda item: item[1])
        if not events:
            return _reply("You have no saved countdowns.")
        return _reply(" ".join(self._until(name, day) for name, day in events))

    @_locked
    def countdown_delete(self, name: str):
        name = _clean(name, 80).lower()
        events = self._load("countdowns", {})
        if events.pop(name, None) is None:
            return _no(f"You have no countdown called {name}.")
        self._save("countdowns", events)
        return _reply(f"Deleted the countdown {name}.")

    # ---- journal -------------------------------------------------------------------------------------------
    @_locked
    def journal_add(self, text: str):
        text = str(text).strip()[:MAX_TEXT]
        if not text:
            return _no("Say what to write.")
        entries = self._load("journal", [])
        if len(entries) >= MAX_ENTRIES:
            return _no("The journal is full.")
        entries.append({"at": self._clock().isoformat(), "text": text})
        self._save("journal", entries)
        return _reply("Added to your journal.")

    @_locked
    def journal_today(self):
        today = self._clock().date().isoformat()
        lines = [f"{e['at'][11:16]} {e['text']}" for e in self._load("journal", []) if e["at"][:10] == today]
        return _reply("\n".join(lines) or "Nothing in today's journal yet.")

    @_locked
    def journal_search(self, query: str):
        wanted = _clean(query).lower()
        if not wanted:
            return _no("Say what to search for.")
        hits = [e for e in self._load("journal", []) if wanted in e["text"].lower()]
        if not hits:
            return _reply(f"Nothing in your journal mentions {wanted}.")
        lines = [f"{e['at'][:10]}: {e['text']}" for e in reversed(hits[-5:])]
        return _reply(f"{len(hits)} entries mention {wanted}.\n" + "\n".join(lines))

    # ---- shopping list -------------------------------------------------------------------------------------
    @_locked
    def shopping_add(self, item: str):
        item = _clean(item)
        items = self._load("shopping", [])
        if not item:
            return _no("Say what to add.")
        if item.lower() in (i.lower() for i in items):
            return _reply(f"{item} is already on the shopping list.")
        if len(items) >= 500:
            return _no("The shopping list is full.")
        items.append(item)
        self._save("shopping", items)
        return _reply(f"Added {item} to the shopping list.")

    @_locked
    def shopping_remove(self, item: str):
        wanted = _clean(item).lower()
        items = self._load("shopping", [])
        kept = [i for i in items if i.lower() != wanted]
        if len(kept) == len(items):
            return _no(f"{wanted} is not on the shopping list.")
        self._save("shopping", kept)
        return _reply(f"Removed {wanted} from the shopping list.")

    @_locked
    def shopping_read(self):
        items = self._load("shopping", [])
        return _reply("On your shopping list: " + ", ".join(items) + "." if items else "Your shopping list is empty.")

    @_locked
    def shopping_clear(self):
        self._save("shopping", [])
        return _reply("Shopping list cleared.")

    # ---- snippets ------------------------------------------------------------------------------------------
    @_locked
    def snippet_save(self, name: str, text: str):
        name, text = _clean(name, 60).lower(), str(text).strip()
        if not name or not text:
            return _no("Give the snippet a name and some text.")
        if len(text) > MAX_TEXT:
            return _no("That snippet is too long.")
        if is_sensitive(name, text):
            return _no("I will not save that: it looks like a password, key or card number.")
        snippets = self._load("snippets", {})
        if name in snippets and snippets[name] != text:
            return _no(f"You already have a snippet called {name}. Delete it first.")
        snippets[name] = text
        self._save("snippets", snippets)
        return _reply(f"Saved the snippet {name}.")

    @_locked
    def snippet_copy(self, name: str):
        name = _clean(name, 60).lower()
        text = self._load("snippets", {}).get(name)
        if text is None:
            return _no(f"You have no snippet called {name}.")
        if self._set_clipboard is None:
            return _no("The clipboard is not available.")
        result = self._set_clipboard(text)
        if isinstance(result, dict) and not result.get("verified", True):
            return _no("I could not confirm the clipboard changed.")
        return _reply(f"Your {name} is on the clipboard.")

    @_locked
    def snippet_list(self):
        names = list(self._load("snippets", {}))
        return _reply("Saved snippets: " + ", ".join(names) + "." if names else "You have no saved snippets.")

    @_locked
    def snippet_delete(self, name: str):
        name = _clean(name, 60).lower()
        snippets = self._load("snippets", {})
        if snippets.pop(name, None) is None:
            return _no(f"You have no snippet called {name}.")
        self._save("snippets", snippets)
        return _reply(f"Deleted the snippet {name}.")

    # ---- tools ---------------------------------------------------------------------------------------------
    def tools(self) -> dict:
        s, i = "string", "integer"

        def tool(description, function, fields=None, required=(), approval=False):
            return Tool(description, function, fields or {}, required, approval)

        return {
            "stopwatch_start": tool("Start or resume the stopwatch.", self.stopwatch_start),
            "stopwatch_lap": tool("Record a stopwatch lap.", self.stopwatch_lap),
            "stopwatch_status": tool("Read the stopwatch time and laps.", self.stopwatch_status),
            "stopwatch_stop": tool("Stop the stopwatch.", self.stopwatch_stop),
            "stopwatch_reset": tool("Reset the stopwatch and its laps.", self.stopwatch_reset, approval=True),
            "pomodoro_start": tool("Start pomodoro cycles of 25 minutes work, 5 minutes break.",
                                   self.pomodoro_start, {"cycles": i}),
            "pomodoro_stop": tool("Stop the running pomodoro.", self.pomodoro_stop),
            "habit_add": tool("Start tracking a daily habit.", self.habit_add, {"name": s}, ("name",)),
            "habit_done": tool("Mark a habit done today.", self.habit_done, {"name": s}, ("name",)),
            "habit_list": tool("List habits and streaks.", self.habit_list),
            "habit_delete": tool("Delete a habit.", self.habit_delete, {"name": s}, ("name",), True),
            "expense_add": tool("Record an expense.", self.expense_add, {"amount": s, "category": s}, ("amount",)),
            "expense_total": tool("Total expenses for today, week, month or all.", self.expense_total,
                                  {"period": s, "category": s}),
            "expense_delete_last": tool("Delete the last expense.", self.expense_delete_last, approval=True),
            "expense_clear": tool("Delete every expense.", self.expense_clear, approval=True),
            "countdown_save": tool("Save a named event date.", self.countdown_save, {"name": s, "date": s},
                                   ("name", "date"),
                                   lambda args: args.get("name", "").strip().lower()
                                   in self._load("countdowns", {})),
            "countdown_days": tool("Days until a saved event.", self.countdown_days, {"name": s}, ("name",)),
            "countdown_list": tool("List saved countdowns.", self.countdown_list),
            "countdown_delete": tool("Delete a countdown.", self.countdown_delete, {"name": s}, ("name",), True),
            "journal_add": tool("Append to the daily journal.", self.journal_add, {"text": s}, ("text",)),
            "journal_today": tool("Read today's journal.", self.journal_today),
            "journal_search": tool("Search the journal.", self.journal_search, {"query": s}, ("query",)),
            "shopping_add": tool("Add an item to the shopping list.", self.shopping_add, {"item": s}, ("item",)),
            "shopping_remove": tool("Remove an item from the shopping list.", self.shopping_remove, {"item": s},
                                    ("item",), True),
            "shopping_read": tool("Read the shopping list.", self.shopping_read),
            "shopping_clear": tool("Clear the shopping list.", self.shopping_clear, approval=True),
            "snippet_save": tool("Save a named text snippet (never passwords or card numbers).", self.snippet_save,
                                 {"name": s, "text": s}, ("name", "text")),
            "snippet_copy": tool("Put a saved snippet on the clipboard.", self.snippet_copy, {"name": s},
                                 ("name",), True),
            "snippet_list": tool("List saved snippet names.", self.snippet_list),
            "snippet_delete": tool("Delete a snippet.", self.snippet_delete, {"name": s}, ("name",), True),
        }
