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
_TIMED_FACT = re.compile(r"remember for (\d{1,8}) (second|minute|hour|day)s? that (.+)", re.I)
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


def handle_personal(request: str, store, now=None, *, planner=None) -> str | None:
    """Handle only unambiguous commands; other requests return to the agent."""
    request = request.strip().rstrip(".?!")
    now = now or datetime.now().astimezone()
    lower = request.casefold()
    if lower in {"enable live captions", "disable live captions"}:
        enabled = lower.startswith("enable")
        store.set_preference("voice_captions", "1" if enabled else "0")
        return "Live captions enabled." if enabled else "Live captions disabled."
    if lower == "clear voice vocabulary":
        store.set_preference("voice_vocabulary", "")
        return "Voice vocabulary cleared."
    if found := re.fullmatch(r"add ([\w -]{2,40}) to (?:my )?voice vocabulary", request, re.I):
        word = found[1].strip()
        if not word or not any(c.isalpha() for c in word):
            return "Please provide a word or name."
        words = store.preference("voice_vocabulary").splitlines()
        words = [w for w in words if w.casefold() != word.casefold()]
        store.set_preference("voice_vocabulary", "\n".join([*words, word][-20:]))
        return f"Added {word} to local speech recognition hints."
    if match := re.fullmatch(r"link (.{1,120}?) to (.{1,240})", request, re.I):
        fact = f"{match[1]} is linked to {match[2]}"
        store.remember(fact)
        return f"Remembered: {fact}"
    if match := re.fullmatch(r"what(?:'s| is) connected to (.+)", request, re.I):
        return "\n".join(store.connections(match[1])) or "No saved connections."
    if match := re.fullmatch(r"correct memory (.+?) to (.+)", request, re.I):
        return "Memory updated." if store.correct(*match.groups()) else "No unique change matched that memory."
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
        facts = store.recall(query)
        return "\n".join(f"- {fact}" for fact in facts) if facts else "No matching memory."
    if asked := re.fullmatch(r"(?:what|which) (?:did|have) (?:i|we) (?:ask|asked|say|said|do|done|talk(?:ed)?)"
                             r"(?: you)?(?: to)?(?: about| for)? (.+)|(?:search|look through) my "
                             r"(?:memory|history) for (.+)", request.strip(" ?"), re.I):
        hits = store.vectors.search(asked[1] or asked[2], ("turn",), 5)
        return ("Earlier I did this:\n" + "\n".join(f"- {hit.created[:10]}: {hit.text}" for hit in hits)
                if hits else "I do not find that in what we did before.")
    if lower in {"forget my history", "forget what we did", "clear my history", "forget our past sessions"}:
        return f"Forgot {store.vectors.forget('turn')} earlier exchanges. Your saved facts are untouched."
    if lower in {"list reminders", "what are my reminders"}:
        rows = store.pending_reminders()
        if not rows:
            return "No pending reminders."
        return "\n".join(f"{number}: {message} at {due}" for number, message, due in rows)
    if planner and lower in {"prepare for my next meeting", "brief me on my next meeting"}:
        event = planner.next_event()
        if not event.get("title"):
            return event["say"]
        notes = store.recall(event["title"], limit=5)
        return "\n".join([event["say"], *notes, planner.list_tasks()["say"]])
    if lower in {"morning briefing", "give me my morning briefing"}:
        due_today = [f"{message} at {datetime.fromisoformat(due).astimezone(now.tzinfo):%H:%M}"
                     for _, message, due in store.pending_reminders()
                     if datetime.fromisoformat(due).astimezone(now.tzinfo).date() == now.date()]
        agenda = "; ".join(due_today) if due_today else "No reminders due today."
        report = f"{now:%A, %d %B %Y}. {agenda}"
        if planner:
            report += "\n" + planner.agenda()["say"] + "\n" + planner.list_tasks()["say"]
        return report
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
    timed = _TIMED_FACT.fullmatch(request)
    if timer or duration or timed:
        if timed:
            amount_text, unit, message = timed.groups()
        else:
            message, amount_text, unit = ("Timer", *timer.groups()) if timer else duration.groups()
        amount = int(amount_text)
        if not 1 <= amount <= 525600:
            return "Choose a time between one second and one year."
        due = now + timedelta(**{unit.lower() + "s": amount})
        if due - now > timedelta(days=365):
            return "Choose a time within one year."
        if timed:
            if not store.remember(message, until=due):
                return "That fact is already permanent. Its retention has not changed."
            return f"Temporary memory expires at {due:%Y-%m-%d %H:%M:%S}."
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
