"""Small daily helps with chance made predictable: choices, teams, gift draws, ideas and calming exercises."""

import random
import re
import threading
import time
import unittest
from datetime import date, timedelta

from jarvis.tools.skills_decide import (
    AFFIRMATIONS,
    BALL,
    BREATHING,
    MEALS,
    MOVES,
    PROVERBS,
    STRETCH_BREAK,
    WORKOUTS,
    DecideSkills,
    _items,
)

TODAY = date(2026, 12, 21)
ODD_VALUES = (
    "",
    " ",
    "-1",
    "0",
    "1e999",
    "nan",
    "inf",
    "9" * 400,
    "\ud83d",
    "\U0001f600",
    "x" * 100_000,
    "a,b,c" * 10_000,
    ",,,",
    "and",
    "or",
    " or and ",
    "None",
    "a\n" * 50_000,
)


class FixedRng:
    """choice() takes the item at a chosen position; shuffle() reverses."""

    def __init__(self, index=0):
        self.index = index

    def choice(self, items):
        return items[self.index % len(items)]

    def shuffle(self, items):
        items.reverse()


class RotatingRng(FixedRng):
    def shuffle(self, items):
        items.append(items.pop(0))


def run_with_timeout(function, seconds=15.0):
    box = {}

    def work():
        try:
            box["value"] = function()
        except BaseException as error:  # noqa: BLE001 - re-raised below
            box["error"] = error

    thread = threading.Thread(target=work, daemon=True)
    thread.start()
    thread.join(seconds)
    if thread.is_alive():
        raise AssertionError("call did not finish in time")
    if "error" in box:
        raise box["error"]
    return box["value"]


class DecideCase(unittest.TestCase):
    def setUp(self):
        self.copied = []
        self.make(FixedRng())

    def make(self, rng, copy=True):
        self.skills = DecideSkills(rng=rng, today=lambda: TODAY, copy=self.copied.append if copy else None)
        self.tools = self.skills.tools()

    def say(self, name, *args, **kwargs):
        reply = self.tools[name].function(*args, **kwargs)
        self.assertIsInstance(reply["say"], str)
        self.assertIsInstance(reply["verified"], bool)
        return reply["say"]

    def refused(self, name, *args, **kwargs):
        reply = self.tools[name].function(*args, **kwargs)
        self.assertFalse(reply["verified"], reply["say"])
        return reply["say"]


class ListReadingTests(unittest.TestCase):
    def test_simple_lists(self):
        for text, expected in (
            ("pizza or sushi", ["pizza", "sushi"]),
            ("pizza, sushi or tacos", ["pizza", "sushi", "tacos"]),
            ("pizza, sushi, or tacos", ["pizza", "sushi", "tacos"]),
            ("a, b and c", ["a", "b and c"]),  # one comma: "b and c" could be one thing
            ("a, b, and c", ["a", "b", "c"]),
            ("tea and coffee", ["tea", "coffee"]),
            ("tea\ncoffee\n\nwater", ["tea", "coffee", "water"]),
            ("tea; coffee", ["tea", "coffee"]),
            ("  pizza .  or  sushi. ", ["pizza", "sushi"]),
            ("one", ["one"]),
            ("", []),
            (" , ,, ", []),
            ("or", []),
        ):
            self.assertEqual(_items(text), expected, text)

    def test_and_and_or_inside_an_item_are_kept_when_there_are_commas(self):
        self.assertEqual(_items("rock and roll, jazz"), ["rock and roll", "jazz"])
        self.assertEqual(_items("salt and pepper, ketchup"), ["salt and pepper", "ketchup"])
        self.assertEqual(_items("jazz, rock and roll"), ["jazz", "rock and roll"])
        self.assertEqual(_items("black and white\ncolour or mono"), ["black and white", "colour", "mono"])

    def test_words_that_only_contain_and_or_or_are_not_split(self):
        self.assertEqual(_items("Orlando or Andorra"), ["Orlando", "Andorra"])
        self.assertEqual(_items("sandwich, ordinary"), ["sandwich", "ordinary"])
        self.assertEqual(_items("Sandy and Randy"), ["Sandy", "Randy"])


class ChoiceTests(DecideCase):
    def test_decide_picks_each_option_in_turn(self):
        for index, expected in enumerate(("pizza", "sushi", "tacos")):
            self.make(FixedRng(index))
            self.assertEqual(self.say("decide_for_me", "pizza, sushi or tacos"), f"Go with {expected}.")

    def test_decide_never_answers_with_half_an_item(self):
        answers = set()
        for index in range(2):
            self.make(FixedRng(index))
            answers.add(self.say("decide_for_me", "rock and roll, jazz"))
        self.assertEqual(answers, {"Go with rock and roll.", "Go with jazz."})

    def test_decide_needs_two_options(self):
        for text in ("", "one", "   ", "or", "pizza,", "\ud83d"):
            self.assertIn("at least two options", self.refused("decide_for_me", text), text)

    def test_the_real_random_generator_picks_from_the_list(self):
        tools = DecideSkills().tools()
        seen = {tools["decide_for_me"].function("red, green or blue")["say"] for _ in range(200)}
        self.assertEqual(seen, {"Go with red.", "Go with green.", "Go with blue."})

    def test_shuffle(self):
        self.assertEqual(self.say("shuffle_list", "a, b, c"), "A shuffled order: c, b, a.")
        self.assertIn("Give me some items", self.refused("shuffle_list", ""))
        self.assertEqual(self.say("shuffle_list", "solo"), "A shuffled order: solo.")
        for seed in range(30):
            self.make(random.Random(seed))
            said = self.say("shuffle_list", "a, b, c, d, e")
            self.assertEqual(sorted(re.findall(r"\b[a-e]\b", said)), list("abcde"), said)

    def test_magic_8_ball(self):
        for index in range(len(BALL)):
            self.make(FixedRng(index))
            self.assertEqual(self.say("magic_8_ball", "will it rain?"), BALL[index])
        self.assertIn(self.say("magic_8_ball"), BALL)
        self.assertEqual(len(set(BALL)), len(BALL))

    def test_rock_paper_scissors_all_nine_outcomes(self):
        beats = {"rock": "scissors", "paper": "rock", "scissors": "paper"}
        for mine in MOVES:
            for index, theirs in enumerate(MOVES):
                self.make(FixedRng(index))
                outcome = "It is a draw." if mine == theirs else "You win." if beats[mine] == theirs else "I win."
                self.assertEqual(
                    self.say("rock_paper_scissors", mine), f"You chose {mine}; I chose {theirs}. {outcome}"
                )
        self.assertEqual(MOVES, ("rock", "paper", "scissors"))

    def test_rock_paper_scissors_reading_and_refusals(self):
        self.assertIn("You chose rock", self.say("rock_paper_scissors", " ROCK "))
        for bad in ("lizard", "", "rocks", "paper scissors", "\ud83d", "None"):
            self.assertIn("Say rock, paper or scissors", self.refused("rock_paper_scissors", bad), bad)

    def test_the_game_is_fair_over_many_throws(self):
        tools = DecideSkills(rng=random.Random(7)).tools()
        tally = {"draw": 0, "win": 0, "lose": 0}
        for _ in range(3000):
            said = tools["rock_paper_scissors"].function("rock")["say"]
            tally["draw" if "draw" in said else "win" if "You win" in said else "lose"] += 1
        for count in tally.values():
            self.assertTrue(900 < count < 1100, tally)


class TeamTests(DecideCase):
    def test_two_teams_from_a_known_shuffle(self):
        self.assertEqual(self.say("pick_teams", "a, b, c, d, e"), "Team 1: e, c, a. Team 2: d, b.")
        self.assertEqual(self.say("pick_teams", "a, b, c, d", "2"), "Team 1: d, b. Team 2: c, a.")
        self.assertEqual(self.say("pick_teams", "a, b, c, d, e, f", "3"), "Team 1: f, c. Team 2: e, b. Team 3: d, a.")

    def test_teams_cover_everyone_once_and_differ_by_at_most_one(self):
        for seed in range(100):
            people = [f"p{n}" for n in range(random.Random(seed).randint(2, 11))]
            teams = random.Random(seed + 1).randint(2, min(4, len(people)))
            self.make(random.Random(seed))
            said = self.say("pick_teams", ", ".join(people), str(teams))
            groups = [g.split(", ") for g in re.findall(r"Team \d+: ([^.]*)\.", said)]
            self.assertEqual(len(groups), teams, said)
            self.assertEqual(sorted(sum(groups, [])), sorted(people), said)
            sizes = [len(g) for g in groups]
            self.assertLessEqual(max(sizes) - min(sizes), 1, said)

    def test_number_of_teams_is_checked(self):
        self.assertIn("at least 3 names to make 3 teams", self.refused("pick_teams", "a, b", "3"))
        self.assertIn("at least 2 names to make 2 teams", self.refused("pick_teams", "a", "2"))
        self.assertIn("at least 2 names", self.refused("pick_teams", "", "2"))
        for teams in ("0", "1", "-3", "", "1.9"):
            self.assertTrue(self.say("pick_teams", "a, b, c, d", teams).startswith("Team 1:"), teams)
        self.assertEqual(self.say("pick_teams", "a, b, c, d", "1.9").count("Team"), 2)
        for teams in ("1e999", "inf", "9" * 400):
            self.assertIn("names to make", self.refused("pick_teams", "a, b, c", teams), teams)
        for teams in ("abc", "nan"):
            with self.assertRaises(ValueError, msg=teams):
                self.tools["pick_teams"].function("a, b, c", teams)
        with self.assertRaises(ValueError):
            self.tools["pick_teams"].function("a, b, c", "-inf")


class GiftDrawTests(DecideCase):
    @staticmethod
    def pairs(text):
        return re.findall(r"^(.+?) gives to (.+)$", text, re.M)

    def test_a_draw_is_a_cycle_free_of_self_gifts_and_is_copied_not_spoken(self):
        names = ["Ann", "Bob", "Cy", "Dee", "Eve"]
        for seed in range(200):
            self.copied.clear()
            self.make(random.Random(seed))
            said = self.say("secret_santa", ", ".join(names))
            self.assertEqual(len(self.copied), 1, seed)
            pairs = self.pairs(self.copied[0])
            self.assertEqual([giver for giver, _ in pairs], names)  # everyone gives once
            self.assertEqual(sorted(taker for _, taker in pairs), sorted(names))  # everyone receives once
            self.assertTrue(all(giver != taker for giver, taker in pairs), (seed, pairs))
            for name in names:
                self.assertNotIn(name, said, "the pairings must not be spoken")
            self.assertNotIn("gives to", said)
            self.assertIn("Drew gifts for 5 people", said)
            self.assertIn("clear the clipboard", said)

    def test_three_people_always_work(self):
        for seed in range(100):
            self.copied.clear()
            self.make(random.Random(seed))
            self.say("secret_santa", "A, B, C")
            pairs = self.pairs(self.copied[0])
            self.assertTrue(all(giver != taker for giver, taker in pairs), pairs)
            self.assertEqual(len({taker for _, taker in pairs}), 3)

    def test_without_a_clipboard_the_draw_is_spoken(self):
        self.make(RotatingRng(), copy=False)
        said = self.say("secret_santa", "A, B, C")
        self.assertEqual(said, "A gives to B. B gives to C. C gives to A.")
        self.assertEqual(self.copied, [])

    def test_a_clipboard_that_fails_never_leads_to_reading_the_list_out(self):
        def broken(text):
            raise OSError("clipboard busy")

        self.skills = DecideSkills(rng=random.Random(1), today=lambda: TODAY, copy=broken)
        said = self.skills.tools()["secret_santa"].function("Ann, Bob, Cy")
        self.assertFalse(said["verified"])
        for name in ("Ann", "Bob", "Cy"):
            self.assertNotIn(name, said["say"])
        self.assertNotIn("gives to", said["say"])

    def test_too_few_or_impossible_draws_are_refused(self):
        for names in ("", "Ann", "Ann, Bob", "A, A, A", "A, A, B", "\ud83d"):
            self.copied.clear()
            reply = self.tools["secret_santa"].function(names)
            self.assertFalse(reply["verified"], names)
            self.assertEqual(self.copied, [], names)

    def test_names_with_and_in_them(self):
        self.make(random.Random(3))
        self.say("secret_santa", "Sandy, Andy, Randy, Orla")
        self.assertEqual(sorted(taker for _, taker in self.pairs(self.copied[0])), ["Andy", "Orla", "Randy", "Sandy"])

    def test_a_draw_is_different_each_time_with_real_chance(self):
        tools = DecideSkills(copy=self.copied.append).tools()
        draws = set()
        for _ in range(30):
            tools["secret_santa"].function("A, B, C, D, E, F")
            draws.add(self.copied[-1])
        self.assertGreater(len(draws), 5)


class IdeaTests(DecideCase):
    def test_proverb_of_the_day_follows_the_date_and_cycles(self):
        for offset in range(40):
            day = TODAY + timedelta(days=offset)
            tools = DecideSkills(today=lambda day=day: day).tools()
            self.assertEqual(tools["proverb_of_day"].function()["say"], PROVERBS[day.toordinal() % len(PROVERBS)])
        today = self.say("proverb_of_day")
        tomorrow = DecideSkills(today=lambda: TODAY + timedelta(days=1)).tools()["proverb_of_day"].function()["say"]
        later = (
            DecideSkills(today=lambda: TODAY + timedelta(days=len(PROVERBS)))
            .tools()["proverb_of_day"]
            .function()["say"]
        )
        self.assertNotEqual(today, tomorrow)
        self.assertEqual(today, later)
        self.assertEqual(self.say("proverb_of_day"), today)

    def test_affirmations(self):
        for index, text in enumerate(AFFIRMATIONS):
            self.make(FixedRng(index))
            self.assertEqual(self.say("affirmation"), text)
        self.assertEqual(len(set(AFFIRMATIONS)), len(AFFIRMATIONS))

    def test_meal_ideas(self):
        for meal, options in MEALS.items():
            for index, option in enumerate(options):
                self.make(FixedRng(index))
                self.assertEqual(self.say("meal_idea", meal.upper()), f"For {meal}, how about {option}?")
        self.make(FixedRng(0))
        for odd in ("", None, "brunch", "\ud83d", "  Lunch "):
            said = self.say("meal_idea", odd)
            self.assertTrue(said.startswith("For lunch" if odd == "  Lunch " else "For dinner"), odd)
        self.assertEqual(self.say("meal_idea"), f"For dinner, how about {MEALS['dinner'][0]}?")
        self.assertEqual(set(MEALS), {"breakfast", "lunch", "dinner", "snack"})

    def test_workout_ideas(self):
        for kind, options in WORKOUTS.items():
            for index, option in enumerate(options):
                self.make(FixedRng(index))
                self.assertEqual(self.say("workout_idea", kind), f"Try {option}. Stop if anything hurts.")
        self.make(FixedRng(0))
        self.assertEqual(self.say("workout_idea", "marathon"), f"Try {WORKOUTS['short'][0]}. Stop if anything hurts.")
        self.assertIn("Stop if anything hurts", self.say("workout_idea", ""))

    def test_breathing_exercises_in_every_wording(self):
        four_seven_eight, box_text, calm_text = BREATHING["478"], BREATHING["box"], BREATHING["calm"]
        self.assertTrue(box_text.startswith("Box breathing"))
        self.assertTrue(four_seven_eight.startswith("4-7-8 breathing"))
        boxes = (
            "box",
            "Box",
            "box breathing",
            "Box Breathing",
            "box (4-4-4-4)",
            "4-4-4-4",
            "square breathing",
            "",
            None,
        )
        for wording in boxes:
            self.assertEqual(self.say("breathing_exercise", wording), box_text, wording)
        for wording in ("478", "4-7-8", "4-7-8 breathing", "4 7 8", "the 4-7-8 method", "478 breath"):
            self.assertEqual(self.say("breathing_exercise", wording), four_seven_eight, wording)
        for wording in ("calm", "relax", "slow breathing", "zzz"):
            self.assertEqual(self.say("breathing_exercise", wording), calm_text, wording)
        self.assertEqual(self.say("breathing_exercise", "\ud83d"), box_text)  # nothing readable left: the default
        self.assertEqual(self.say("breathing_exercise"), box_text)

    def test_stretch_break(self):
        self.assertEqual(self.say("stretch_break"), STRETCH_BREAK)
        self.assertIn("water", STRETCH_BREAK)


class ToolTableTests(DecideCase):
    def test_names_fields_and_required(self):
        self.assertEqual(
            set(self.tools),
            {
                "decide_for_me",
                "shuffle_list",
                "pick_teams",
                "secret_santa",
                "magic_8_ball",
                "rock_paper_scissors",
                "affirmation",
                "proverb_of_day",
                "meal_idea",
                "workout_idea",
                "breathing_exercise",
                "stretch_break",
            },
        )
        required = {
            "decide_for_me": ("options",),
            "shuffle_list": ("items",),
            "pick_teams": ("names",),
            "secret_santa": ("names",),
            "rock_paper_scissors": ("choice",),
        }
        for name, tool in self.tools.items():
            self.assertEqual(tool.required, required.get(name, ()), name)
            self.assertTrue(set(tool.required) <= set(tool.fields), name)
            self.assertFalse(tool.approval, name)
            tool.validate({field: "x" for field in tool.required})
        self.assertEqual(DecideSkills.ACTIONS, set())
        self.assertEqual(self.tools["affirmation"].fields, {})

    def test_every_tool_is_called_once(self):
        sample = {
            "decide_for_me": ("a or b",),
            "shuffle_list": ("a, b",),
            "pick_teams": ("a, b, c",),
            "secret_santa": ("a, b, c",),
            "magic_8_ball": (),
            "rock_paper_scissors": ("rock",),
            "affirmation": (),
            "proverb_of_day": (),
            "meal_idea": (),
            "workout_idea": (),
            "breathing_exercise": (),
            "stretch_break": (),
        }
        self.assertEqual(set(sample), set(self.tools))
        self.make(random.Random(2))
        for name, args in sample.items():
            reply = self.tools[name].function(*args)
            self.assertTrue(reply["verified"], f"{name}: {reply['say']}")
            self.assertTrue(reply["say"].strip(), name)


class OddInputTests(DecideCase):
    def test_every_tool_survives_odd_values(self):
        self.make(random.Random(5))
        started = time.monotonic()
        for name, tool in self.tools.items():
            for value in ODD_VALUES:
                for fields in (tool.fields, tool.required):
                    kwargs = {field: value for field in fields}
                    try:
                        reply = run_with_timeout(lambda tool=tool, kwargs=kwargs: tool.function(**kwargs))
                    except ValueError:
                        continue
                    except AssertionError:
                        self.fail(f"{name} hung on {value[:20]!r}")
                    except Exception as error:  # noqa: BLE001
                        self.fail(f"{name}({value[:20]!r}) raised {type(error).__name__}: {error}")
                    self.assertIsInstance(reply["say"], str)
                    self.assertIsInstance(reply["verified"], bool)
                    self.assertLessEqual(len(reply["say"]), 330, name)
        self.assertLess(time.monotonic() - started, 60)

    def test_none_for_a_field(self):
        for name, tool in self.tools.items():
            if not tool.fields:
                continue
            try:
                tool.function(**{field: None for field in tool.fields})
            except ValueError:
                continue
            except Exception as error:  # noqa: BLE001
                self.fail(f"{name}(None) raised {type(error).__name__}: {error}")

    def test_a_huge_gift_list_does_not_hang(self):
        names = ", ".join(f"person{n}" for n in range(3000))
        said = run_with_timeout(lambda: self.say("secret_santa", names))
        self.assertIn("Drew gifts for 3000 people", said)
        self.assertEqual(len(self.copied[-1].splitlines()), 3000)


if __name__ == "__main__":
    unittest.main()
