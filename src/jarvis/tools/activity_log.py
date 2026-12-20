"""Plain-language summary of what Jarvis did, read from the existing audit table.

The audit table stores only the tool name and the outcome (completed, denied, failed) with a UTC timestamp.
It deliberately holds no typed text, clipboard, passwords or file contents, so this module cannot reveal them
either. It adds no schema: it reads and clears the same ``audit`` rows that ``Store.audit`` writes.
"""
from datetime import UTC, datetime, timedelta

MAX_LINES = 10
_WORDS = {"completed": "done", "denied": "declined", "failed": "failed"}


def _utc(moment: datetime) -> str:
    return moment.astimezone(UTC).strftime("%Y-%m-%d %H:%M:%S")


class ActivityLog:
    def __init__(self, store, clock=lambda: datetime.now().astimezone()):
        self._store, self._clock = store, clock

    def activity_summary(self, hours: int = 0, match: str = ""):
        """Count audited actions per tool and outcome, newest tool first.

        ``hours`` is a look-back window; 0 means since local midnight and -1 means all time. ``match`` keeps only
        tools whose name contains the words (the audit has no app names, so "Word" matches tool names only).
        """
        now = self._clock()
        if hours == 0:
            since = now.replace(hour=0, minute=0, second=0, microsecond=0)
        else:
            since = now - timedelta(hours=hours) if hours > 0 else datetime.min.replace(tzinfo=UTC)
        words = [w for w in match.lower().replace("_", " ").split() if w]
        with self._store.session() as db:
            rows = db.execute("SELECT tool, outcome, MAX(id), COUNT(*) FROM audit WHERE created >= ? "
                              "GROUP BY tool, outcome ORDER BY MAX(id) DESC", (_utc(since),)).fetchall()
        rows = [r for r in rows if all(w in r[0].replace("_", " ").lower() for w in words)]
        total = sum(r[3] for r in rows)
        if not total:
            return {"summary": "I have not done anything in that period" + (f" matching {match}." if match else "."),
                    "total": 0}
        lines = [f"{count} {_WORDS.get(outcome, outcome)}: {tool.replace('_', ' ')}"
                 for tool, outcome, _, count in rows[:MAX_LINES]]
        more = len(rows) - MAX_LINES
        if more > 0:
            lines.append(f"and {more} more kinds of action")
        failed = sum(r[3] for r in rows if r[1] == "failed")
        denied = sum(r[3] for r in rows if r[1] == "denied")
        head = f"{total} actions, {failed} failed, {denied} declined."
        return {"summary": head + " " + "; ".join(lines) + ".", "total": total}

    def activity_clear(self):
        """Delete every audit row. Irreversible, so the registry marks it as needing approval."""
        with self._store.session() as db:
            removed = db.execute("DELETE FROM audit").rowcount
        return {"cleared": removed, "say": f"Cleared the activity log ({removed} entries)."}
