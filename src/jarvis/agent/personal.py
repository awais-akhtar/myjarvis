"""Explicit local memory and reminder commands with deterministic time parsing."""
import random
import re
import time
from datetime import UTC, datetime, timedelta

from ..util.arithmetic import calculate
from ..util.convert import convert
from ..util.quick import quick_answer

_DURATION = re.compile(
    r"^remind me (?:to |about )?(.+?) in (\d+) (second|minute|hour|day)s?$", re.I)
_TIMER = re.compile(r"^set (?:a )?timer for (\d+) (second|minute|hour|day)s?$", re.I)
_AT = re.compile(r"^remind me (?:to |about )?(.+?) at (\d{4}-\d{2}-\d{2} \d{2}:\d{2})$", re.I)


_MONTHS = {name: number for number, name in enumerate(
    ["january", "february", "march", "april", "may", "june", "july", "august", "september", "october", "november",
     "december"], 1)}
_HOLIDAYS = {"christmas": (12, 25), "new year": (1, 1), "new years": (1, 1), "halloween": (10, 31),
             "valentines day": (2, 14), "valentine's day": (2, 14)}


_NAMED_DATE = re.compile(r"(\d{1,2})(?:st|nd|rd|th)? ([a-z]+)(?: (\d{4}))?"
                         r"|([a-z]+) (\d{1,2})(?:st|nd|rd|th)?(?: (\d{4}))?")


def days_until(text: str, now: datetime) -> str | None:
    """Whole days from today to a date such as 25 december, december 25, 2027-01-01 or christmas."""
    text = text.strip(" ?.").lower().replace("the ", "").replace(",", "")
    year = None
    if iso := re.fullmatch(r"(\d{4})-(\d{2})-(\d{2})", text):
        year, month, day = map(int, iso.groups())
    elif text in _HOLIDAYS:
        month, day = _HOLIDAYS[text]
    elif named := _NAMED_DATE.fullmatch(text):
        day_text, month_text, year_text = (
            (named[1], named[2], named[3]) if named[1] else (named[5], named[4], named[6]))
        if month_text not in _MONTHS:
            return None
        month, day, year = _MONTHS[month_text], int(day_text), int(year_text) if year_text else None
    else:
        return None
    try:
        target = datetime(year or now.year, month, day).date()
        if year is None and target < now.date():
            target = datetime(now.year + 1, month, day).date()
    except ValueError:
        return None
    days = (target - now.date()).days
    return "That is today." if days == 0 else f"{days} day{'s' if days != 1 else ''} until {target:%A, %d %B %Y}."


def handle_personal(request: str, store, now=None) -> str | None:
    """Handle only unambiguous commands; other requests return to the agent."""
    request = request.strip().rstrip(".?!")
    now = now or datetime.now().astimezone()
    lower = request.casefold()
    if lower.startswith("remember that "):
        fact = request[14:].strip()
        store.remember(fact)
        return f"Remembered: {fact}"
    if lower in {"what do you remember", "list memories"}:
        facts = store.memories()
        return "\n".join(f"- {fact}" for fact in facts) if facts else "No saved memories."
    if lower.startswith("forget that "):
        fact = request[12:].strip()
        return "Forgotten." if store.forget(fact) else "That exact memory was not found."
    if lower.startswith("what do you remember about "):
        query = request[27:].strip(" ?")
        facts = store.memories(query)
        return "\n".join(f"- {fact}" for fact in facts) if facts else "No matching memory."
    if lower in {"list reminders", "what are my reminders"}:
        rows = store.pending_reminders()
        if not rows:
            return "No pending reminders."
        return "\n".join(f"{number}: {message} at {due}" for number, message, due in rows)
    if lower in {"morning briefing", "give me my morning briefing"}:
        due_today = [f"{message} at {datetime.fromisoformat(due).astimezone(now.tzinfo):%H:%M}"
                     for _, message, due in store.pending_reminders()
                     if datetime.fromisoformat(due).astimezone(now.tzinfo).date() == now.date()]
        agenda = "; ".join(due_today) if due_today else "No reminders due today."
        return f"{now:%A, %d %B %Y}. {agenda}"
    if lower in {"what time is it", "what's the time", "what is the time", "what time is it now"}:
        return f"It is {now:%H:%M}."
    if lower in {"what's the date", "what is the date", "what day is it", "what's today's date", "what is today"}:
        return f"Today is {now:%A, %d %B %Y}."
    if lower in {"how many model calls today", "how many tokens today", "model usage", "show model usage"}:
        used = store.usage_today(now)
        return (f"Today the model was called {used.get('model', 0)} times. "
                f"Learned phrases saved {used.get('saved', 0)} more calls. "
                f"The larger model was asked {used.get('cloud', 0)} times.")
    if lower in {"forget learned phrases", "clear learned phrases"}:
        return f"Forgot {store.forget_phrases()} learned phrases."
    if converted := convert(request) or quick_answer(request, now):
        return converted
    if lower in {"flip a coin", "toss a coin", "heads or tails"}:
        return random.SystemRandom().choice(["Heads.", "Tails."])
    if lower in {"roll a die", "roll a dice", "roll the dice", "roll a six sided die"}:
        return f"You rolled a {random.SystemRandom().randint(1, 6)}."
    if pick := re.fullmatch(r"(?:pick|choose|give me) a (?:random )?number (?:between|from) (\d+) (?:and|to) (\d+)",
                            request, re.I):
        low, high = sorted((int(pick[1]), int(pick[2])))
        return f"{random.SystemRandom().randint(low, high)}."
    if until := re.fullmatch(r"(?:how many days (?:until|till|to)|days (?:until|till|to)) (.+)", request, re.I):
        return days_until(until[1], now)
    if sum_ := re.fullmatch(r"(?:calculate|compute|work out|what is|what's|how much is)\s+(.+)", request, re.I):
        answer = calculate(sum_[1])
        if answer:
            return answer
    cancel = re.fullmatch(r"cancel reminder (\d+)", request, re.I)
    if cancel:
        return "Reminder cancelled." if store.cancel_reminder(int(cancel[1])) else "Pending reminder not found."
    timer = _TIMER.fullmatch(request)
    duration = _DURATION.fullmatch(request)
    if timer or duration:
        message, amount_text, unit = ("Timer", *timer.groups()) if timer else duration.groups()
        amount = int(amount_text)
        if not 1 <= amount <= 525600:
            return "Choose a time between one second and one year."
        due = now + timedelta(**{unit.lower() + "s": amount})
        if due - now > timedelta(days=365):
            return "Choose a time within one year."
        return _schedule(store, message, due)
    at = _AT.fullmatch(request)
    if at:
        try:
            wall = datetime.strptime(at[2], "%Y-%m-%d %H:%M")
            stamp = time.mktime((*wall.timetuple()[:8], -1))
            if time.localtime(stamp)[:5] != wall.timetuple()[:5]:
                return "That local time does not exist on this date. Choose another time."
            due = datetime.fromtimestamp(stamp, UTC).astimezone()
        except ValueError:
            return "Use a valid local date and time, for example 2026-12-16 09:00."
        if due <= now:
            return "Choose a future date and time."
        return _schedule(store, at[1], due)
    if lower.startswith("remind me "):
        return "Give a time, such as 'remind me to stretch in 10 minutes' or 'remind me to call at 2026-12-16 09:00'."
    return None


def _schedule(store, message: str, due: datetime) -> str:
    number = store.add_reminder(message, due)
    return f"Reminder {number} set for {due.strftime('%Y-%m-%d %H:%M %Z')}."
