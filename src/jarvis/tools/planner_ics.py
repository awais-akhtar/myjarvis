"""A small, strict subset of iCalendar (RFC 5545) for moving events in and out of the local calendar.

Read: VEVENT with SUMMARY, DTSTART, DTEND or DURATION-less one-hour default, LOCATION and a simple RRULE
(FREQ=DAILY or WEEKLY, INTERVAL, COUNT, UNTIL, BYDAY). Times are floating (local), UTC ("Z") or date-only
(all day). UTC is converted to the machine's local zone; a TZID parameter is treated as local because zone
databases are out of scope, which is wrong only for calendars exported from another zone. Everything else
(alarms, attendees, exceptions) is ignored rather than guessed at. Events are plain dicts with naive local
datetimes so the planner can store them as JSON.
"""
from datetime import UTC, date, datetime, time, timedelta

MAX_BYTES = 2_000_000
MAX_EVENTS = 5000
_DAYS = ("MO", "TU", "WE", "TH", "FR", "SA", "SU")


def _unfold(text: str) -> list[str]:
    lines: list[str] = []
    for raw in text.replace("\r\n", "\n").replace("\r", "\n").split("\n"):
        if raw[:1] in (" ", "\t") and lines:
            lines[-1] += raw[1:]
        elif raw:
            lines.append(raw)
    return lines


def _unescape(value: str) -> str:
    return value.replace("\\n", " ").replace("\\N", " ").replace("\\,", ",").replace("\\;", ";").replace("\\\\", "\\")


def _escape(value: str) -> str:
    return (value.replace("\\", "\\\\").replace(";", "\\;").replace(",", "\\,")
            .replace("\r", " ").replace("\n", "\\n"))


def _moment(value: str) -> tuple[datetime, bool]:
    """(local naive datetime, is_all_day)."""
    if len(value) == 8:
        parsed = datetime.combine(datetime.strptime(value, "%Y%m%d").date(), time())
        return parsed, True
    if value.endswith("Z"):
        return datetime.strptime(value, "%Y%m%dT%H%M%SZ").replace(tzinfo=UTC).astimezone().replace(tzinfo=None), False
    return datetime.strptime(value[:15], "%Y%m%dT%H%M%S"), False


def _rule(value: str) -> dict | None:
    parts = dict(piece.split("=", 1) for piece in value.split(";") if "=" in piece)
    if parts.get("FREQ") not in ("DAILY", "WEEKLY"):
        return None
    rule = {"freq": parts["FREQ"], "interval": max(1, int(parts.get("INTERVAL", 1)))}
    if "COUNT" in parts:
        rule["count"] = int(parts["COUNT"])
    if "UNTIL" in parts:
        rule["until"] = _moment(parts["UNTIL"])[0].isoformat()
    days = [_DAYS.index(d[-2:]) for d in parts.get("BYDAY", "").split(",") if d[-2:] in _DAYS]
    if days:
        rule["byday"] = sorted(set(days))
    return rule


def parse_ics(text: str) -> list[dict]:
    """Events found in ``text``: title, start, minutes, place, all_day and optional rrule."""
    events: list[dict] = []
    current: dict | None = None
    for line in _unfold(text):
        name, _, value = line.partition(":")
        key = name.split(";")[0].upper()
        if key == "BEGIN" and value.strip().upper() == "VEVENT":
            current = {}
        elif key == "END" and value.strip().upper() == "VEVENT":
            if current and "DTSTART" in current:
                events.append(_finish(current))
            current = None
            if len(events) >= MAX_EVENTS:
                break
        elif current is not None:
            current[key] = value
    return [event for event in events if event]


def _finish(raw: dict) -> dict:
    try:
        start, all_day = _moment(raw["DTSTART"].strip())
        end = _moment(raw["DTEND"].strip())[0] if "DTEND" in raw else start + timedelta(days=1 if all_day else 1 / 24)
        rule = _rule(raw["RRULE"]) if "RRULE" in raw else None
    except (ValueError, KeyError):
        return {}
    event = {"title": _unescape(raw.get("SUMMARY", "Untitled")).strip()[:200] or "Untitled",
             "start": start.isoformat(), "minutes": max(1, int((end - start).total_seconds() // 60)),
             "place": _unescape(raw.get("LOCATION", "")).strip()[:200], "all_day": all_day}
    if rule:
        event["rrule"] = rule
    return event


def occurrences(event: dict, lo: datetime, hi: datetime) -> list[datetime]:
    """Start times of ``event`` that begin in [lo, hi), expanding a DAILY or WEEKLY rule."""
    first = datetime.fromisoformat(event["start"])
    rule = event.get("rrule")
    if not rule:
        return [first] if lo <= first < hi else []
    until = datetime.fromisoformat(rule["until"]) if "until" in rule else None
    # Both frequencies step through days; WEEKLY also filters by weekday and groups by week.
    found, index, day = [], 0, first.date()
    limit = (hi.date() - day).days + 1
    for offset in range(0, max(limit, 0)):
        current = day + timedelta(days=offset)
        moment = datetime.combine(current, first.time())
        if rule["freq"] == "DAILY":
            ok = offset % rule["interval"] == 0
        else:
            weeks = (current - _monday(day)).days // 7
            ok = weeks % rule["interval"] == 0 and current.weekday() in rule.get("byday", [first.weekday()])
        if not ok or moment < first:
            continue
        index += 1
        if (until and moment > until) or index > rule.get("count", 10**9):
            break
        if lo <= moment < hi:
            found.append(moment)
    return found


def _monday(day: date) -> date:
    return day - timedelta(days=day.weekday())


def _stamp(moment: datetime) -> str:
    return moment.strftime("%Y%m%dT%H%M%S")


def write_ics(events: list[dict]) -> str:
    """A VCALENDAR with floating local times, CRLF line ends and escaped text."""
    lines = ["BEGIN:VCALENDAR", "VERSION:2.0", "PRODID:-//Jarvis//Planner//EN"]
    for number, event in enumerate(events, 1):
        start = datetime.fromisoformat(event["start"])
        lines += ["BEGIN:VEVENT", f"UID:jarvis-{event.get('id', number)}@local",
                  f"DTSTAMP:{_stamp(start)}", f"DTSTART:{_stamp(start)}",
                  f"DTEND:{_stamp(start + timedelta(minutes=event['minutes']))}",
                  f"SUMMARY:{_escape(event['title'])}"]
        if event.get("place"):
            lines.append(f"LOCATION:{_escape(event['place'])}")
        if rule := event.get("rrule"):
            text = f"FREQ={rule['freq']};INTERVAL={rule['interval']}"
            text += f";COUNT={rule['count']}" if "count" in rule else ""
            text += f";UNTIL={_stamp(datetime.fromisoformat(rule['until']))}" if "until" in rule else ""
            text += ";BYDAY=" + ",".join(_DAYS[d] for d in rule["byday"]) if "byday" in rule else ""
            lines.append("RRULE:" + text)
        lines.append("END:VEVENT")
    return "\r\n".join([*lines, "END:VCALENDAR", ""])
