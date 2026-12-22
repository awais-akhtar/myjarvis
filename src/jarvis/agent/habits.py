"""What the person usually opens at this hour, learned from the app names and website hosts alone.

A record is an app name or a host with the date and hour it was opened: never a path, address, page, title or
spoken words. Records older than 30 days are dropped. A habit needs three separate days at the same hour, and
at least half of the days on which anything was opened in that hour.
"""
from datetime import datetime, timedelta
from urllib.parse import urlsplit

KEEP_DAYS = 30
MIN_DAYS = 3
STAMP = "%Y-%m-%dT%H"


def opened(tool: str, arguments: dict) -> str:
    """The app name or website host a successful call opened, or an empty string."""
    if tool == "open_app":
        name = str(arguments.get("app", "")).strip().casefold()
        return "" if "\\" in name or "/" in name else name[:60]
    if tool in ("open_url", "browse"):
        url = str(arguments.get("url", "")).strip()
        try:
            host = urlsplit(url if "//" in url else "//" + url).hostname or ""
        except ValueError:
            return ""
        return host.removeprefix("www.")
    return ""


class Habits:
    def __init__(self, saved: dict | None = None):
        self.records = {name: set(stamps) for name, stamps in (saved or {}).items()}

    def add(self, name: str, now: datetime) -> None:
        self.records.setdefault(name, set()).add(now.strftime(STAMP))
        oldest = (now - timedelta(days=KEEP_DAYS)).strftime(STAMP)
        kept = {key: {stamp for stamp in stamps if stamp >= oldest} for key, stamps in self.records.items()}
        self.records = {key: stamps for key, stamps in kept.items() if stamps}

    def usual(self, now: datetime) -> list[str]:
        """Habits for this hour not yet opened today, the most regular first."""
        today = now.date().isoformat()
        oldest = (now - timedelta(days=KEEP_DAYS)).strftime(STAMP)
        days = {name: {stamp[:10] for stamp in stamps
                       if stamp >= oldest and stamp[11:] == f"{now.hour:02d}" and stamp[:10] < today}
                for name, stamps in self.records.items()}
        active = len(set().union(*days.values()))
        found = [name for name, seen in days.items()
                 if len(seen) >= MIN_DAYS and len(seen) * 2 >= active
                 and not any(stamp.startswith(today) for stamp in self.records[name])]
        return sorted(found, key=lambda name: (-len(days[name]), name))

    def saved(self) -> dict:
        return {name: sorted(stamps) for name, stamps in self.records.items()}
