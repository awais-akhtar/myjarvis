"""Local SQLite persistence for audit events, memory, reminders and chat history."""
import json
import sqlite3
from contextlib import closing, contextmanager
from datetime import UTC, datetime
from pathlib import Path


class Store:
    def __init__(self, directory: Path):
        directory.mkdir(parents=True, exist_ok=True)
        self.path = directory / "assistant.sqlite3"
        with self.session() as db:
            db.executescript("""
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
            """)

    def connect(self):
        return sqlite3.connect(self.path)

    @contextmanager
    def session(self):
        with closing(self.connect()) as db, db:
            yield db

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

    def remember(self, fact: str) -> None:
        fact = fact.strip()
        if not fact or len(fact) > 1000:
            raise ValueError("Memory must contain 1 to 1000 characters")
        with self.session() as db:
            db.execute("INSERT OR IGNORE INTO memories(fact) VALUES (?)", (fact,))

    def memories(self, query: str = "", limit: int = 20) -> list[str]:
        with self.session() as db:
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
            result = db.execute("DELETE FROM memories WHERE fact = ?", (fact.strip(),))
            return result.rowcount > 0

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

    def briefing_enabled(self) -> bool:
        with self.session() as db:
            row = db.execute("SELECT value FROM preferences WHERE key = 'daily_briefing'").fetchone()
        return bool(row and row[0] == "1")

    def set_briefing_enabled(self, enabled: bool) -> None:
        with self.session() as db:
            db.execute("INSERT OR REPLACE INTO preferences(key, value) VALUES ('daily_briefing', ?)",
                       ("1" if enabled else "0",))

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

    def count(self, kind: str, now: datetime | None = None) -> None:
        """Record one model call ("model") or one call that a learned phrase saved ("saved")."""
        day = (now or datetime.now()).date().isoformat()
        with self.session() as db:
            db.execute("INSERT INTO usage(day, kind, calls) VALUES (?, ?, 1) "
                       "ON CONFLICT(day, kind) DO UPDATE SET calls = calls + 1", (day, kind))

    def usage_today(self, now: datetime | None = None) -> dict[str, int]:
        day = (now or datetime.now()).date().isoformat()
        with self.session() as db:
            return dict(db.execute("SELECT kind, calls FROM usage WHERE day = ?", (day,)).fetchall())
