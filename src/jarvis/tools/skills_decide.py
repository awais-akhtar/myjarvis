"""Small helps for daily choices and moods: pick for me, teams, gift draws, meal and workout ideas, calming exercises.

Chance is injectable so every answer can be tested. Nothing here reads or changes the computer.
"""

from __future__ import annotations

import random
import re
from datetime import date

from .base import Tool
from .daily_common import no, reply

S = "string"
BALL = [
    "It is certain.",
    "Without a doubt.",
    "Yes, definitely.",
    "Most likely.",
    "Signs point to yes.",
    "Ask again later.",
    "Hard to say right now.",
    "I would not count on it.",
    "My answer is no.",
    "Very doubtful.",
]
AFFIRMATIONS = [
    "You have handled hard days before, and you can handle this one.",
    "Small steps still move you forward.",
    "You do not have to be perfect to be good at this.",
    "Rest is part of the work, not a break from it.",
    "You are allowed to take up space.",
    "Progress, not perfection.",
    "One thing at a time is enough.",
    "You learn something every time you try.",
    "Being kind to yourself is a skill you can practise.",
    "What you did today counts, even if it feels small.",
]
PROVERBS = [
    "A journey of a thousand miles begins with a single step.",
    "Measure twice, cut once.",
    "The best time to plant a tree was twenty years ago; the second best time is now.",
    "Slow and steady wins the race.",
    "Many hands make light work.",
    "Do not put all your eggs in one basket.",
    "A stitch in time saves nine.",
    "Fall seven times, stand up eight.",
    "Well begun is half done.",
]
MEALS = {
    "breakfast": [
        "porridge with fruit and honey",
        "scrambled eggs on toast",
        "yoghurt with granola and berries",
        "a banana and peanut butter wrap",
        "omelette with spinach and cheese",
    ],
    "lunch": [
        "a chicken and avocado salad",
        "tomato soup with a grilled cheese sandwich",
        "a tuna and sweetcorn wrap",
        "egg fried rice with vegetables",
        "hummus and veggie pitta pockets",
    ],
    "dinner": [
        "pasta with garlic, tomatoes and basil",
        "a vegetable stir-fry with noodles",
        "baked salmon with rice and greens",
        "chicken curry with flatbread",
        "bean and cheese quesadillas with salsa",
    ],
    "snack": [
        "apple slices with peanut butter",
        "a handful of nuts and raisins",
        "carrots and hummus",
        "popcorn",
        "a boiled egg and a piece of fruit",
    ],
}
WORKOUTS = {
    "short": [
        "20 squats, 10 push-ups and a 30 second plank, twice through",
        "5 minutes of jumping jacks and high knees",
        "10 lunges each leg, 15 sit-ups and a wall sit for 30 seconds",
    ],
    "stretch": [
        "neck rolls, shoulder circles, a standing forward fold and a seated twist, 30 seconds each",
        "hip flexor stretch, hamstring stretch and a cat-cow, a minute each",
    ],
    "walk": ["a brisk 20 minute walk around the block", "10 minutes out and 10 minutes back at a quicker pace"],
}
BREATHING = {
    "box": "Box breathing: breathe in for 4, hold for 4, breathe out for 4, hold for 4. Repeat 4 times.",
    "478": "4-7-8 breathing: breathe in through the nose for 4, hold for 7, breathe out slowly through the mouth "
           "for 8. "
    "Repeat 4 times.",
    "calm": "Slow breathing: breathe in for 4 and out for 6, letting your shoulders drop. Keep going for a minute.",
}
STRETCH_BREAK = (
    "Stand up. Roll your shoulders back 5 times. Tilt your head to each side for 10 seconds. Reach up high, "
    "then touch your toes. Look at something far away for 20 seconds. Drink some water."
)
MOVES = ("rock", "paper", "scissors")


def _items(text: str) -> list[str]:
    """A spoken list: "pizza or sushi", "a, b and c". Commas and new lines win, so "rock and roll, jazz" is two."""
    said = str(text)
    if re.search(r"[,;\n]", said):
        parts = re.split(r"[,;\n]", said)
        commas = len(re.findall(r"[,;\n]", said))
        # the last item may still hold the closing "or" / "and" of a list: "a, b or c" and "a, b, and c"
        closing = r"\bor\b|\band\b" if commas >= 2 else r"\bor\b"
        last = re.split(closing, parts[-1])
        parts = [*parts[:-1], *last]
    else:
        parts = re.split(r"\bor\b|\band\b", said)
    cleaned = [re.sub(r"^(?:and|or)\s+", "", p.strip(" ."), flags=re.I).strip(" .") for p in parts]
    return [p for p in cleaned if p]


class DecideSkills:
    ACTIONS: set[str] = set()

    def __init__(self, rng=None, today=date.today, copy=None):
        self._rng, self._today, self._copy = rng or random.Random(), today, copy

    def _daily(self, choices: list[str]) -> str:
        return choices[self._today().toordinal() % len(choices)]

    def decide_for_me(self, options: str):
        items = _items(options)
        if len(items) < 2:
            return no("Give me at least two options, such as pizza or sushi.")
        return reply(f"Go with {self._rng.choice(items)}.")

    def shuffle_list(self, items: str):
        order = _items(items)
        self._rng.shuffle(order)
        return reply("A shuffled order: " + ", ".join(order) + ".") if order else no("Give me some items to shuffle.")

    def pick_teams(self, names: str, teams: str = "2"):
        people = _items(names)
        try:
            count = max(2, int(min(float(teams or 2), len(people) + 1)))  # more teams than people is refused below
        except (TypeError, ValueError, OverflowError):
            raise ValueError("I need the number of teams as a number") from None
        if len(people) < count:
            return no(f"I need at least {count} names to make {count} teams.")
        self._rng.shuffle(people)
        groups = [people[i::count] for i in range(count)]
        return reply(" ".join(f"Team {n}: {', '.join(g)}." for n, g in enumerate(groups, 1)))

    def secret_santa(self, names: str):
        people = _items(names)
        if len(people) < 3:
            return no("A gift draw needs at least three people.")
        for _ in range(200):
            order = people[:]
            self._rng.shuffle(order)
            if all(a != b for a, b in zip(people, order, strict=True)):
                lines = "\n".join(f"{a} gives to {b}" for a, b in zip(people, order, strict=True))
                if self._copy:
                    try:
                        self._copy(lines)
                    except Exception:  # never fall back to reading the draw aloud
                        return no("I could not copy the draw, so I did not read it out. Try again.")
                    return reply(
                        f"Drew gifts for {len(people)} people. The list is copied, not read out, so nobody "
                        "hears it. Paste it somewhere private, then clear the clipboard: its history may keep a copy."
                    )
                return reply(lines.replace("\n", ". ") + ".")
        return no("I could not make a fair draw. Try again.")

    def magic_8_ball(self, question: str = ""):
        return reply(self._rng.choice(BALL))

    def rock_paper_scissors(self, choice: str):
        mine = str(choice).strip().lower()
        if mine not in MOVES:
            return no("Say rock, paper or scissors.")
        theirs = self._rng.choice(MOVES)
        beats = {"rock": "scissors", "paper": "rock", "scissors": "paper"}
        outcome = "It is a draw." if mine == theirs else "You win." if beats[mine] == theirs else "I win."
        return reply(f"You chose {mine}; I chose {theirs}. {outcome}")

    def affirmation(self):
        return reply(self._rng.choice(AFFIRMATIONS))

    def proverb_of_day(self):
        return reply(self._daily(PROVERBS))

    def meal_idea(self, meal: str = "dinner"):
        kind = str(meal or "dinner").strip().lower()
        kind = kind if kind in MEALS else "dinner"
        return reply(f"For {kind}, how about {self._rng.choice(MEALS[kind])}?")

    def workout_idea(self, kind: str = "short"):
        key = str(kind or "short").strip().lower()
        key = key if key in WORKOUTS else "short"
        return reply(f"Try {self._rng.choice(WORKOUTS[key])}. Stop if anything hurts.")

    def breathing_exercise(self, kind: str = "box"):
        key = re.sub(r"[^a-z0-9]", "", str(kind or "box").lower())
        if "478" in key:
            return reply(BREATHING["478"])
        if "box" in key or "4444" in key or "square" in key or not key:
            return reply(BREATHING["box"])
        return reply(BREATHING["calm"])

    def stretch_break(self):
        return reply(STRETCH_BREAK)

    def tools(self):
        return {
            "decide_for_me": Tool(
                "Pick one of several options for me.", self.decide_for_me, {"options": S}, ("options",)
            ),
            "shuffle_list": Tool("Put a list in random order.", self.shuffle_list, {"items": S}, ("items",)),
            "pick_teams": Tool("Split names into teams.", self.pick_teams, {"names": S, "teams": S}, ("names",)),
            "secret_santa": Tool(
                "Draw who gives a gift to whom; the list is copied, not spoken.",
                self.secret_santa,
                {"names": S},
                ("names",),
            ),
            "magic_8_ball": Tool(
                "Answer a yes or no question the magic 8 ball way.", self.magic_8_ball, {"question": S}
            ),
            "rock_paper_scissors": Tool(
                "Play rock paper scissors.", self.rock_paper_scissors, {"choice": S}, ("choice",)
            ),
            "affirmation": Tool("A kind thought for the moment.", self.affirmation, {}),
            "proverb_of_day": Tool("A proverb for today.", self.proverb_of_day, {}),
            "meal_idea": Tool("A meal idea: breakfast, lunch, dinner or snack.", self.meal_idea, {"meal": S}),
            "workout_idea": Tool("A quick workout idea: short, stretch or walk.", self.workout_idea, {"kind": S}),
            "breathing_exercise": Tool(
                "A guided breathing exercise: box, 4-7-8 or calm.", self.breathing_exercise, {"kind": S}
            ),
            "stretch_break": Tool("A one minute desk stretch break.", self.stretch_break, {}),
        }
