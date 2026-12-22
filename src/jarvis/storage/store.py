"""Local SQLite persistence for audit events, memory, reminders and chat history."""
import hashlib
import json
import re
import sqlite3
from contextlib import closing, contextmanager
from datetime import UTC, datetime, timedelta
from pathlib import Path

from .vector_memory import VectorMemory

REPAIR_DAYS = 180


class Store:
    def __init__(self, directory: Path):
        directory.mkdir(parents=True, exist_ok=True)
        self.path = directory / "assistant.sqlite3"
        with self.session() as db:
            db.executescript("""
                CREATE TABLE IF NOT EXISTS problem (
                    id INTEGER PRIMARY KEY CHECK(id = 1), state TEXT NOT NULL
                );
                CREATE TABLE IF NOT EXISTS audit (
                    id INTEGER PRIMARY KEY, created TEXT DEFAULT CURRENT_TIMESTAMP,
                    tool TEXT NOT NULL, outcome TEXT NOT NULL
                );
                CREATE TABLE IF NOT EXISTS history (
                    id INTEGER PRIMARY KEY, messages TEXT NOT NULL
                );
                CREATE TABLE IF NOT EXISTS memories (
                    id INTEGER PRIMARY KEY, fact TEXT NOT NULL UNIQUE,
                    created TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP
                );
                CREATE TABLE IF NOT EXISTS reminders (
                    id INTEGER PRIMARY KEY, message TEXT NOT NULL,
                    due_at TEXT NOT NULL, delivered_at TEXT
                );
                CREATE INDEX IF NOT EXISTS reminders_due
                    ON reminders(due_at) WHERE delivered_at IS NULL;
                CREATE TABLE IF NOT EXISTS preferences (
                    key TEXT PRIMARY KEY, value TEXT NOT NULL
                );
                CREATE TABLE IF NOT EXISTS phrases (
                    sentence TEXT PRIMARY KEY, command TEXT NOT NULL
                );
                CREATE TABLE IF NOT EXISTS usage (
                    day TEXT NOT NULL, kind TEXT NOT NULL, calls INTEGER NOT NULL DEFAULT 0,
                    PRIMARY KEY (day, kind)
                );
                CREATE TABLE IF NOT EXISTS briefing_deliveries (
                    day TEXT PRIMARY KEY, delivered_at TEXT NOT NULL
                );
                CREATE TABLE IF NOT EXISTS repairs (
                    id INTEGER PRIMARY KEY, created TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP,
                    playbook TEXT NOT NULL, subject TEXT NOT NULL, cause TEXT NOT NULL, fix TEXT NOT NULL,
                    verified INTEGER NOT NULL
                );
                CREATE INDEX IF NOT EXISTS repairs_fix ON repairs(playbook, fix);
            """)
            if "expires" not in {row[1] for row in db.execute("PRAGMA table_info(memories)")}:
                db.execute("ALTER TABLE memories ADD COLUMN expires REAL")
            db.execute("CREATE INDEX IF NOT EXISTS memory_expiry ON memories(expires) WHERE expires IS NOT NULL")
            permanent = db.execute("SELECT fact FROM memories WHERE expires IS NULL ORDER BY id DESC LIMIT 1000")
            facts = [row[0] for row in permanent]
        self.vectors = VectorMemory(self.path)
        self.vectors.sync("fact", facts)

    def connect(self):
        return sqlite3.connect(self.path)

    @contextmanager
    def session(self):
        with closing(self.connect()) as db, db:
            yield db

    def problem(self):
        with self.session() as db:
            row = db.execute("SELECT state FROM problem WHERE id = 1").fetchone()
        return json.loads(row[0]) if row else None

    def save_problem(self, state):
        with self.session() as db:
            if state is None:
                db.execute("DELETE FROM problem")
            else:
                db.execute("INSERT OR REPLACE INTO problem VALUES (1, ?)", (json.dumps(state),))

    def audit(self, tool: str, outcome: str):
        with self.session() as db:
            db.execute("INSERT INTO audit(tool, outcome) VALUES (?, ?)", (tool, outcome))

    def save(self, messages: list):
        with self.session() as db:
            db.execute("INSERT OR REPLACE INTO history(id, messages) VALUES (1, ?)", (json.dumps(messages),))

    def load(self):
        with self.session() as db:
            row = db.execute("SELECT messages FROM history WHERE id = 1").fetchone()
        return json.loads(row[0]) if row else []

    @staticmethod
    def _expire(db):
        db.execute("DELETE FROM memories WHERE expires <= ?", (datetime.now(UTC).timestamp(),))

    def remember(self, fact: str, *, until: datetime | None = None) -> bool:
        fact = fact.strip()
        if not fact or len(fact) > 1000:
            raise ValueError("Memory must contain 1 to 1000 characters")
        with self.session() as db:
            self._expire(db)
            if until is not None:
                if until.tzinfo is None:
                    raise ValueError("Memory expiry needs a timezone")
                # Temporary facts never enter the persistent semantic index.
                return bool(db.execute("INSERT INTO memories(fact, expires) VALUES (?, ?) ON CONFLICT(fact) DO UPDATE "
                                       "SET expires = excluded.expires WHERE memories.expires IS NOT NULL",
                                       (fact, until.timestamp())).rowcount)
            db.execute("INSERT INTO memories(fact) VALUES (?) ON CONFLICT(fact) DO UPDATE SET expires = NULL", (fact,))
        self.vectors.add("fact", fact)
        return True

    def memories(self, query: str = "", limit: int = 20) -> list[str]:
        with self.session() as db:
            self._expire(db)
            if query:
                rows = db.execute("SELECT fact FROM memories WHERE fact LIKE ? ESCAPE '\\' "
                                  "ORDER BY id DESC LIMIT ?",
                                  ("%" + query.replace("\\", "\\\\").replace("%", "\\%")
                                   .replace("_", "\\_") + "%", limit)).fetchall()
            else:
                rows = db.execute("SELECT fact FROM memories ORDER BY id DESC LIMIT ?", (limit,)).fetchall()
        return [row[0] for row in rows]

    def forget(self, fact: str) -> bool:
        with self.session() as db:
            removed = db.execute("DELETE FROM memories WHERE fact = ?", (fact.strip(),)).rowcount > 0
        self.vectors.forget("fact", fact)
        return removed

    def correct(self, old: str, new: str) -> bool:
        """Replace one exact fact and keep semantic lookup consistent with the authoritative store."""
        old, new = old.strip(), new.strip()
        if not new or len(new) > 1000:
            raise ValueError("Memory must contain 1 to 1000 characters")
        with self.session() as db:
            self._expire(db)
            changed = db.execute("UPDATE OR IGNORE memories SET fact = ?, created = CURRENT_TIMESTAMP WHERE fact = ? "
                                 "RETURNING expires", (new, old)).fetchone()
        if changed and changed[0] is None:
            self.vectors.forget("fact", old)
            self.vectors.add("fact", new)
        return bool(changed)

    def connections(self, topic: str, limit=10) -> list[str]:
        """Walk up to two hops of explicitly saved relations. Deleting a fact removes its edge."""
        edges = []
        for fact in self.memories(limit=1000):
            match = re.fullmatch(r"(.{1,120}?) (?:uses|is linked to|belongs to|depends on|works on|"
                                 r"is part of|is stored in|is maintained by) (.{1,240})", fact, re.I)
            if match:
                edges.append((self._key(match[1]), self._key(match[2]), fact))
        frontier, selected = {self._key(topic)}, []
        for _ in range(2):
            following = set()
            for left, right, fact in edges:
                if (left in frontier or right in frontier) and fact not in selected:
                    selected.append(fact)
                    if len(selected) == limit:
                        return selected
                    following.update((left, right))
            frontier = following - frontier
        return selected

    def recall(self, query: str, limit: int = 5) -> list[str]:
        """Saved facts that contain the words asked about, then those that are merely close to them."""
        near = [hit.text for hit in self.vectors.search(query, ("fact",), limit)]
        return list(dict.fromkeys(self.memories(query, limit) + self.connections(query, limit) + near))[:limit]

    def related(self, request: str, limit: int = 3) -> list[str]:
        """What was saved or done in earlier sessions that bears on this request."""
        return [hit.text for hit in self.vectors.search(request, ("fact", "turn"), limit, floor=0.4)]

    def remember_turn(self, order: str, answer: str) -> None:
        self.vectors.add("turn", f"{order.strip()[:160]} -> {str(answer).strip()[:200]}")

    def add_reminder(self, message: str, due_at: datetime) -> int:
        message = message.strip()
        if not message or len(message) > 1000:
            raise ValueError("Reminder must contain 1 to 1000 characters")
        if due_at.tzinfo is None:
            raise ValueError("Reminder time needs a timezone")
        due = due_at.astimezone(UTC).isoformat()
        with self.session() as db:
            result = db.execute("INSERT INTO reminders(message, due_at) VALUES (?, ?)", (message, due))
            return result.lastrowid

    def due_reminders(self, now: datetime) -> list[tuple[int, str]]:
        if now.tzinfo is None:
            raise ValueError("Current time needs a timezone")
        with self.session() as db:
            return db.execute("SELECT id, message FROM reminders WHERE delivered_at IS NULL "
                              "AND due_at <= ? ORDER BY due_at, id",
                              (now.astimezone(UTC).isoformat(),)).fetchall()

    def mark_reminder_delivered(self, reminder_id: int, now: datetime) -> None:
        with self.session() as db:
            db.execute("UPDATE reminders SET delivered_at = ? WHERE id = ? AND delivered_at IS NULL",
                       (now.astimezone(UTC).isoformat(), reminder_id))

    def pending_reminders(self) -> list[tuple[int, str, str]]:
        with self.session() as db:
            return db.execute("SELECT id, message, due_at FROM reminders WHERE delivered_at IS NULL "
                              "ORDER BY due_at, id").fetchall()

    def cancel_reminder(self, reminder_id: int) -> bool:
        with self.session() as db:
            result = db.execute("DELETE FROM reminders WHERE id = ? AND delivered_at IS NULL", (reminder_id,))
            return result.rowcount > 0

    def preference(self, key: str) -> str:
        with self.session() as db:
            row = db.execute("SELECT value FROM preferences WHERE key = ?", (key,)).fetchone()
        return row[0] if row else ""

    def set_preference(self, key: str, value: str) -> None:
        with self.session() as db:
            db.execute("INSERT OR REPLACE INTO preferences(key, value) VALUES (?, ?)", (key, value))

    def briefing_enabled(self) -> bool:
        return self.preference("daily_briefing") == "1"

    def set_briefing_enabled(self, enabled: bool) -> None:
        self.set_preference("daily_briefing", "1" if enabled else "0")

    def claim_daily_briefing(self, now: datetime, hour: int = 9) -> bool:
        """Reserve one delivery during the local morning; repeated polls cannot duplicate it."""
        if now.tzinfo is None:
            raise ValueError("Current time needs a timezone")
        if not hour <= now.hour < 12:
            return False
        with self.session() as db:
            result = db.execute("INSERT OR IGNORE INTO briefing_deliveries(day, delivered_at) VALUES (?, ?)",
                                (now.date().isoformat(), now.astimezone(UTC).isoformat()))
            return result.rowcount == 1

    @staticmethod
    def _key(sentence: str) -> str:
        return " ".join(sentence.casefold().split())

    def learned(self, sentence: str) -> str | None:
        """The command that the model once chose for this exact sentence."""
        with self.session() as db:
            row = db.execute("SELECT command FROM phrases WHERE sentence = ?", (self._key(sentence),)).fetchone()
        return row[0] if row else None

    def learn(self, sentence: str, command: str) -> None:
        with self.session() as db:
            db.execute("INSERT OR REPLACE INTO phrases(sentence, command) VALUES (?, ?)",
                       (self._key(sentence), command))

    def forget_phrases(self) -> int:
        with self.session() as db:
            return db.execute("DELETE FROM phrases").rowcount

    @staticmethod
    def _strategy_key(goal):
        normalized = " ".join(goal.casefold().split())
        return "strategy:" + hashlib.sha256(normalized.encode()).hexdigest() + ":"

    def record_strategy(self, goal: str, approach: int, verified: bool):
        self.count(f"{self._strategy_key(goal)}{approach}:{int(verified)}")

    def strategy_scores(self, goal: str, now=None):
        """Smoothed success rates for repeated observations. Retain thirty calendar days."""
        cutoff = ((now or datetime.now()).date() - timedelta(days=29)).isoformat()
        prefix = self._strategy_key(goal)
        with self.session() as db:
            db.execute("DELETE FROM usage WHERE day < ? AND kind GLOB 'strategy:*'", (cutoff,))
            rows = db.execute("SELECT kind, SUM(calls) FROM usage WHERE kind GLOB ? AND day >= ? GROUP BY kind",
                              (prefix + "*", cutoff)).fetchall()
        counts = {}
        for key, count in rows:
            approach, verified = map(int, key[len(prefix):].split(":"))
            counts.setdefault(approach, [0, 0])[verified] = count
        return {n: (wins + 1) / (wins + losses + 2) for n, (losses, wins) in counts.items()
                if wins + losses >= 2}

    def record_repair(self, playbook: str, subject: str, cause: str, fix: str, verified: bool) -> None:
        """What was tried for which kind of trouble and whether a fresh measurement said it worked. Kept 180 days."""
        with self.session() as db:
            db.execute("DELETE FROM repairs WHERE created < datetime('now', ?)", (f"-{REPAIR_DAYS} days",))
            db.execute("INSERT INTO repairs(playbook, subject, cause, fix, verified) VALUES (?, ?, ?, ?, ?)",
                       (playbook, subject.casefold()[:60], cause, fix, int(verified)))

    def repair_samples(self, playbook="", fix="", subject="", limit=10):
        """Counts include only recent measured outcomes, even if no new repair has triggered cleanup."""
        filters = ["created >= datetime('now', ?)"]
        args = [f"-{REPAIR_DAYS} days"]
        for column, value in (("playbook", playbook), ("fix", fix), ("subject", subject.casefold()[:60])):
            if value:
                filters.append(f"{column} = ?")
                args.append(value)
        with self.session() as db:
            return db.execute("SELECT playbook, fix, SUM(verified), COUNT(*) FROM repairs WHERE "
                              + " AND ".join(filters) + " GROUP BY playbook, fix ORDER BY MAX(id) DESC LIMIT ?",
                              (*args, limit)).fetchall()

    def repair_rate(self, playbook: str, fix: str, subject="") -> float | None:
        """Smoothed share of times this fix worked, or None until it has been tried at least twice."""
        samples = self.repair_samples(playbook, fix, subject)
        if not samples:
            return None
        _, _, wins, total = samples[0]
        return (wins + 1) / (total + 2) if total >= 2 else None

    def repair_history(self, playbook: str = "", subject: str = "", limit: int = 5) -> list[tuple]:
        """(when, playbook, subject, cause, fix, verified) of the latest repairs, newest first."""
        query = ("SELECT created, playbook, subject, cause, fix, verified FROM repairs "
                 "WHERE created >= datetime('now', ?)")
        args: list = [f"-{REPAIR_DAYS} days"]
        for column, value in (("playbook", playbook), ("subject", subject.casefold())):
            if value:
                query += f" AND {column} = ?"
                args.append(value)
        with self.session() as db:
            return db.execute(query + " ORDER BY id DESC LIMIT ?", (*args, limit)).fetchall()

    def count(self, kind: str, now: datetime | None = None) -> None:
        """Increment a local daily counter."""
        day = (now or datetime.now()).date().isoformat()
        with self.session() as db:
            db.execute("INSERT INTO usage(day, kind, calls) VALUES (?, ?, 1) "
                       "ON CONFLICT(day, kind) DO UPDATE SET calls = calls + 1", (day, kind))

    def usage_today(self, now: datetime | None = None) -> dict[str, int]:
        day = (now or datetime.now()).date().isoformat()
        with self.session() as db:
            return dict(db.execute("SELECT kind, calls FROM usage WHERE day = ? AND kind NOT GLOB 'strategy:*'",
                                   (day,)).fetchall())
