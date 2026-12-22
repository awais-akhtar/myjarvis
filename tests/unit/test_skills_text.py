"""Text jobs on what was said or what is on the clipboard."""

import base64
import hashlib
import json
import threading
import time
import unittest
import urllib.parse

from jarvis.tools.skills_text import LONG, MAX_TEXT, MORSE, NATO, TextSkills

ODD_TEXTS = (
    "",
    " ",
    "\n\n",
    "\ud83d",
    "\ude00 half an emoji",
    "\U0001f600 whole emoji \u00e9\u00e8 \u4e2d\u6587 \u0627\u0644\u0639\u0631\u0628\u064a\u0629",
    "\x00\x01\x02",
    "a" * 100_000,
    "word " * 60_000,
    "line\n" * 100_000,
    "[" * 5000,
    "{" * 5000 + "}" * 5000,
    "9" * 400,
    "-" * 500,
    ". " * 500,
    "====",
    "%",
    "%ZZ",
    "None",
    "\u202e\u200b\ufeff",
)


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


class TextCase(unittest.TestCase):
    def setUp(self):
        self.copied = []
        self.clipboard_text = ""
        self.skills = TextSkills(clipboard=lambda: self.clipboard_text, copy=self.copied.append)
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


class ShapeTests(TextCase):
    def test_change_case(self):
        self.assertEqual(self.say("change_case", "upper", "Hello World"), "HELLO WORLD")
        self.assertEqual(self.say("change_case", "UPPERCASE", "Hello World"), "HELLO WORLD")
        self.assertEqual(self.say("change_case", "lower", "Hello World"), "hello world")
        self.assertEqual(self.say("change_case", "lowercase", "Hello World"), "hello world")
        self.assertEqual(self.say("change_case", "swap", "Hello World"), "hELLO wORLD")
        self.assertEqual(
            self.say("change_case", "sentence", "hello world. it is me! ok? yes"), "Hello world. It is me! Ok? Yes"
        )
        self.assertEqual(self.say("change_case", " Upper ", "x"), "X")

    def test_title_case_keeps_apostrophes_and_numbers(self):
        self.assertEqual(self.say("change_case", "title", "they're bill's 3rd friend"), "They're Bill's 3rd Friend")
        self.assertEqual(self.say("change_case", "title", "hELLO wORLD"), "Hello World")
        self.assertEqual(self.say("change_case", "title", "line one\nline two"), "Line One\nLine Two")
        self.assertEqual(self.say("change_case", "title", "(hello) \u00e9cole"), "(Hello) \u00c9cole")
        self.assertEqual(self.say("change_case", "title", "o\u2019neil's"), "O\u2019neil's")

    def test_unknown_case_is_refused(self):
        self.assertIn("Choose upper", self.refused("change_case", "wobbly", "text"))
        self.assertIn("Choose upper", self.refused("change_case", "", "text"))

    def test_reverse_slug_acronym(self):
        self.assertEqual(self.say("reverse_text", "stressed"), "desserts")
        self.assertEqual(self.say("reverse_text", "ab\ncd"), "dc\nba")
        self.assertEqual(self.say("slugify", "Hello, World! 2026"), "hello-world-2026")
        self.assertEqual(self.say("slugify", "  --Many   spaces__here--  "), "many-spaces-here")
        self.assertEqual(self.say("slugify", "H\u00e9llo, W\u00f6rld! Caf\u00e9"), "hello-world-cafe")
        self.assertEqual(self.say("slugify", "!!!"), "")
        self.assertEqual(self.say("acronym_of", "portable network graphics"), "The acronym is PNG.")
        self.assertEqual(self.say("acronym_of", "as soon as possible, 24/7"), "The acronym is ASAP27.")
        self.assertEqual(self.say("acronym_of", "!!!"), "The acronym is .")

    def test_empty_text_uses_the_clipboard(self):
        self.clipboard_text = "from the clipboard"
        self.assertEqual(self.say("change_case", "upper"), "FROM THE CLIPBOARD")
        self.assertEqual(self.say("reverse_text", ""), "draobpilc eht morf")
        self.assertEqual(self.say("reverse_text", "spoken"), "nekops")  # said text wins over the clipboard
        self.assertEqual(self.say("word_frequency", top="1"), "Most used: from 1 time.")

    def test_no_text_anywhere_is_a_value_error_for_every_text_tool(self):
        for name, tool in self.tools.items():
            if "text" not in tool.fields or name == "lorem_ipsum":
                continue
            for blank in ("", "   ", "\n\t"):
                kwargs = {"case": "upper", "text": blank} if name == "change_case" else {"text": blank}
                with self.assertRaises(ValueError, msg=f"{name} {blank!r}") as caught:
                    tool.function(**kwargs)
                self.assertIn("no text", str(caught.exception).lower())

    def test_a_clipboard_that_fails_or_is_not_text_counts_as_empty(self):
        def broken():
            raise OSError("clipboard busy")

        for source in (broken, lambda: None, lambda: 42, lambda: b"bytes"):
            tools = TextSkills(clipboard=source, copy=self.copied.append).tools()
            with self.assertRaises(ValueError):
                tools["reverse_text"].function("")
        no_clipboard = TextSkills().tools()
        with self.assertRaises(ValueError):
            no_clipboard["reverse_text"].function("")
        self.assertEqual(no_clipboard["reverse_text"].function("abc")["say"], "cba")


class LineTests(TextCase):
    def test_sort_lines(self):
        self.assertEqual(self.say("sort_lines", "b\nA\nc"), "Sorted 3 lines. A\nb\nc")
        self.assertEqual(self.say("sort_lines", "b\nA\nc", "z-a"), "Sorted 3 lines. c\nb\nA")
        self.assertEqual(self.say("sort_lines", "b\nA\nc", "descending"), "Sorted 3 lines. c\nb\nA")
        self.assertEqual(self.say("sort_lines", "b\n\n  \nA"), "Sorted 2 lines. A\nb")
        self.assertEqual(self.say("sort_lines", "10\n9\n2"), "Sorted 3 lines. 10\n2\n9")  # text order, not numbers

    def test_dedupe_lines(self):
        self.assertEqual(self.say("dedupe_lines", "a\nA \nb\na"), "Removed 2 repeated lines. a\nb")
        self.assertEqual(self.say("dedupe_lines", "x\ny"), "Removed 0 repeated lines. x\ny")

    def test_number_lines(self):
        self.assertEqual(self.say("number_lines", "milk\neggs"), "Numbered 2 lines. 1. milk\n2. eggs")

    def test_a_hundred_thousand_lines_are_quick_and_copied(self):
        text = "\n".join(f"{n % 1000:03d}" for n in range(40_000))  # 160,000 characters
        started = time.monotonic()
        said = run_with_timeout(lambda: self.say("sort_lines", text))
        self.assertLess(time.monotonic() - started, 5)
        self.assertTrue(said.startswith("Sorted 40000 lines."))
        self.assertIn("copied", said)
        self.assertEqual(self.copied[-1].count("\n") + 1, 40_000)
        self.assertEqual(self.copied[-1].splitlines()[:3], ["000", "000", "000"])


class FindingTests(TextCase):
    def test_emails(self):
        self.assertEqual(
            self.say("extract_emails", "mail bob@x.com, and Bob@x.com. or jo.e+tag@sub.example.co.uk!"),
            "3 email addresses: bob@x.com, Bob@x.com, jo.e+tag@sub.example.co.uk",
        )
        self.assertEqual(self.say("extract_emails", "bob@x.com bob@x.com"), "1 email address: bob@x.com")
        self.assertEqual(self.say("extract_emails", "nobody at example dot com @ home"), "I found no email addresses.")

    def test_a_long_run_without_an_at_sign_cannot_hang_the_email_finder(self):
        for text in ("a" * 190_000, "1" * 190_000, "a.b" * 60_000, "-" * 190_000, "x@" * 90_000):
            started = time.monotonic()
            run_with_timeout(lambda text=text: self.tools["extract_emails"].function(text))
            self.assertLess(time.monotonic() - started, 3)

    def test_urls(self):
        self.assertEqual(
            self.say("extract_urls", "see https://a.com/x). and www.b.org, then http://c.net/p?q=1; done."),
            "3 links: https://a.com/x, www.b.org, http://c.net/p?q=1",
        )
        self.assertEqual(self.say("extract_urls", "no links here"), "I found no links.")

    def test_numbers(self):
        self.assertEqual(
            self.say("extract_numbers", "costs 1,200.50 and -3 and 7 plus 0.5"),
            "4 numbers: 1,200.50, -3, 7, 0.5",
        )
        self.assertEqual(self.say("extract_numbers", "none"), "I found no numbers.")

    def test_word_frequency(self):
        said = self.say("word_frequency", "the cat the dog the end cat is on a mat", "2")
        self.assertEqual(said, "Most used: the 3 times, cat 2 times.")
        self.assertIn("Most used: ", self.say("word_frequency", "alpha beta alpha"))
        self.assertEqual(self.say("word_frequency", "a an of to"), "No words found.")  # only short words
        self.assertEqual(self.say("word_frequency", "don't don't won't", "1"), "Most used: don't 2 times.")
        words = " ".join(f"w{chr(97 + i % 26)}{chr(97 + i // 26)}x" for i in range(100))
        many = self.say("word_frequency", words, "500")
        self.assertLessEqual(many.count(" times"), 20)  # never more than twenty
        self.assertEqual(self.say("word_frequency", "xyz xyz", "0"), "Most used: xyz 2 times.")  # at least one
        self.assertEqual(self.say("word_frequency", "xyz xyz", "inf"), "Most used: xyz 2 times.")
        for bad in ("abc", "nan"):
            with self.assertRaises(ValueError, msg=bad):
                self.tools["word_frequency"].function("xyz", bad)


class CheckTests(TextCase):
    def test_palindromes(self):
        self.assertIn("is a palindrome", self.say("palindrome_check", "A man, a plan, a canal: Panama"))
        self.assertIn("is a palindrome", self.say("palindrome_check", "Racecar"))
        self.assertIn("is a palindrome", self.say("palindrome_check", "12321"))
        self.assertIn("is not a palindrome", self.say("palindrome_check", "hello"))
        self.assertIn("is not a palindrome", self.say("palindrome_check", "!!!"))  # no letters at all
        self.assertLess(len(self.say("palindrome_check", "x" * 5000)), 120)  # only the start is quoted back

    def test_anagrams(self):
        self.assertEqual(self.say("anagram_check", "Listen", "Silent"), "They are anagrams.")
        self.assertEqual(self.say("anagram_check", "Dormitory", "dirty room!"), "They are anagrams.")
        self.assertEqual(self.say("anagram_check", "abc", "abd"), "They are not anagrams.")
        self.assertEqual(self.say("anagram_check", "abc", "abcc"), "They are not anagrams.")
        self.assertEqual(self.say("anagram_check", "", ""), "They are not anagrams.")
        self.assertEqual(self.say("anagram_check", "!!", "??"), "They are not anagrams.")
        self.assertEqual(self.say("anagram_check", None, None), "They are not anagrams.")

    def test_reading_time(self):
        self.assertEqual(
            self.say("reading_time", "word " * 230), "230 words take about 1 minute(s) to read and 2 to say aloud."
        )
        self.assertEqual(
            self.say("reading_time", "word " * 460), "460 words take about 2 minute(s) to read and 4 to say aloud."
        )
        self.assertEqual(self.say("reading_time", "one"), "1 word takes about 1 minute(s) to read and 1 to say aloud.")
        self.assertIn(
            "2300 words take about 10 minute(s) to read and 18 to say aloud", self.say("reading_time", "w " * 2300)
        )

    def test_text_diff(self):
        self.assertEqual(self.say("text_diff", "a b c", "a b c"), "They are the same.")
        self.assertEqual(self.say("text_diff", "a  b\nc", "a b c"), "They are the same.")  # spacing is ignored
        self.assertEqual(self.say("text_diff", "a b c", "a x c"), "1 difference: replace 'b' -> 'x'.")
        self.assertEqual(self.say("text_diff", "a b", "a b c"), "1 difference: insert '' -> 'c'.")
        self.assertEqual(self.say("text_diff", "a b c", "a c"), "1 difference: delete 'b' -> ''.")
        many = self.say("text_diff", " ".join(["a", "x"] * 10), " ".join(["a", "y"] * 10))
        self.assertTrue(many.startswith("10 differences: "))
        self.assertEqual(many.count("replace"), 6)  # lists at most six
        self.assertEqual(self.say("text_diff", "", ""), "They are the same.")
        self.assertEqual(self.say("text_diff", None, "a"), "1 difference: insert '' -> 'a'.")

    def test_a_big_diff_is_quick(self):
        started = time.monotonic()
        self.say("text_diff", "a " * 30000, "b " * 30000)
        self.assertLess(time.monotonic() - started, 10)

    def test_json_check(self):
        self.assertEqual(
            self.say("json_check", '{"a": 1}'), "Valid JSON: an object with 1 key. The tidy version is copied."
        )
        self.assertEqual(json.loads(self.copied[-1]), {"a": 1})
        self.assertEqual(self.copied[-1], '{\n  "a": 1\n}')
        self.assertIn("an object with 2 keys", self.say("json_check", '{"a": 1, "b": [1, 2]}'))
        self.assertIn("a list of 3 items", self.say("json_check", "[1, 2, 3]"))
        self.assertIn("a single value", self.say("json_check", "42"))
        self.assertIn("a single value", self.say("json_check", "null"))
        self.assertEqual(json.loads(self.copied[-1]), None)
        self.assertEqual(self.skills.json_check('{"name": "caf\u00e9"}')["say"][:11], "Valid JSON:")
        self.assertIn("caf\u00e9", self.copied[-1])  # not turned into escapes

    def test_json_errors_name_the_place(self):
        said = self.refused("json_check", '{"a": 1,}')
        self.assertIn("That is not valid JSON", said)
        self.assertRegex(said, r"line 1, column \d+")
        self.assertIn("line 2", self.refused("json_check", '{\n"a": }'))
        self.assertEqual(self.copied, [])

    def test_json_without_a_clipboard_does_not_claim_to_copy(self):
        tools = TextSkills().tools()
        self.assertEqual(tools["json_check"].function("[1]")["say"], "Valid JSON: a list of 1 item.")

    def test_json_nested_too_deeply_is_a_polite_refusal(self):
        said = self.refused("json_check", "[" * 100_000)
        self.assertIn("nested too deeply", said)
        deep = "[" * 900 + "]" * 900
        reply = self.tools["json_check"].function(deep)
        self.assertIn("Valid JSON", reply["say"])


class EncodingTests(TextCase):
    def test_nato(self):
        self.assertEqual(self.say("nato_spell", "ab 1!"), "Alfa Bravo 1 !")
        self.assertEqual(self.say("nato_spell", "XYZ"), "X-ray Yankee Zulu")
        self.assertEqual(len(NATO), 26)
        spelled = self.say("nato_spell", "abcdefghijklmnopqrstuvwxyz")
        self.assertTrue(spelled.startswith("Alfa Bravo Charlie Delta Echo Foxtrot"))
        self.assertEqual(self.copied[-1], " ".join(NATO.values()))  # long, so it is copied whole

    def test_morse_encode_and_decode(self):
        self.assertEqual(self.say("morse_code", "sos"), "... --- ...")
        self.assertEqual(self.say("morse_code", "SOS", "encode"), "... --- ...")
        self.assertEqual(self.say("morse_code", "... --- ..."), "sos")
        self.assertEqual(self.say("morse_code", "... --- ...", "decode"), "sos")
        self.assertEqual(self.say("morse_code", "sos", "decode"), "?")  # not Morse: one unknown symbol
        self.assertEqual(self.say("morse_code", "hello world"), ".... . .-.. .-.. --- / .-- --- .-. .-.. -..")
        self.assertEqual(self.say("morse_code", ".... . .-.. .-.. --- / .-- --- .-. .-.. -.."), "hello world")
        self.assertEqual(self.say("morse_code", "a1"), ".- .----")

    def test_morse_table_round_trips(self):
        for char, code in MORSE.items():
            self.assertEqual(self.say("morse_code", char), code)
            self.assertEqual(self.say("morse_code", code), char)
        self.assertEqual(len(set(MORSE.values())), 36)  # no two letters share a code
        sentence = "the quick brown fox 0123456789"
        encoded = self.say("morse_code", sentence)
        self.assertEqual(self.say("morse_code", encoded), sentence)

    def test_morse_with_nothing_to_encode_says_so(self):
        for text in ("\ud83d", "!?!", "\u00e9\u00e8"):
            self.assertIn("nothing there I can write in Morse", self.refused("morse_code", text))

    def test_base64(self):
        self.assertEqual(self.say("base64_text", "hello"), "aGVsbG8=")
        self.assertEqual(self.say("base64_text", "aGVsbG8=", "decode"), "hello")
        self.assertEqual(self.say("base64_text", " aGVsbG8= \n", "decode"), "hello")
        for text in ("hello", "caf\u00e9 \U0001f600", "a", "ab", "abc", "line\nbreak", "\u4e2d\u6587"):
            encoded = self.say("base64_text", text)
            self.assertEqual(encoded, base64.b64encode(text.encode()).decode())
            self.assertEqual(self.say("base64_text", encoded, "decode"), text)

    def test_bad_base64_is_refused(self):
        for text in ("!!!!", "====", "aGVsbG8", "not base64 at all", "/w=="):  # the last one decodes to a lone 0xff
            self.assertIn("not valid base 64", self.refused("base64_text", text, "decode"), text)

    def test_url_encoding(self):
        self.assertEqual(self.say("url_encode_text", "a b&c/\u00e9"), "a%20b%26c%2F%C3%A9")
        self.assertEqual(self.say("url_encode_text", "a%20b%26c%2F%C3%A9", "decode"), "a b&c/\u00e9")
        for text in ("plain", "100% sure?", "x=1&y=2", "\u4e2d\u6587 \U0001f600"):
            encoded = self.say("url_encode_text", text)
            self.assertEqual(encoded, urllib.parse.quote(text, safe=""))
            self.assertEqual(self.say("url_encode_text", encoded, "decode"), text)
        self.assertEqual(self.say("url_encode_text", "%ZZ", "decode"), "%ZZ")

    def test_hashes_match_known_values(self):
        self.assertEqual(self.say("hash_text", "abc", "md5"), "MD5: 900150983cd24fb0d6963f7d28e17f72")
        self.assertEqual(self.say("hash_text", "abc", "sha1"), "SHA1: a9993e364706816aba3e25717850c26c9cd0d89d")
        self.assertEqual(
            self.say("hash_text", "abc"),
            "SHA256: ba7816bf8f01cfea414140de5dae2223b00361a396177a9cb410ff61f20015ad",
        )
        self.assertEqual(
            self.say("hash_text", "abc", "sha-256"),
            "SHA256: ba7816bf8f01cfea414140de5dae2223b00361a396177a9cb410ff61f20015ad",
        )
        self.assertTrue(self.say("hash_text", "abc", "SHA512").startswith("SHA512: ddaf35a193617aba"))
        self.assertEqual(self.say("hash_text", "abc", "sha512")[8:], hashlib.sha512(b"abc").hexdigest())
        self.assertEqual(
            self.say("hash_text", "caf\u00e9", "md5"), "MD5: " + hashlib.md5("caf\u00e9".encode()).hexdigest()
        )
        self.assertIn("Use sha256", self.refused("hash_text", "abc", "crc32"))
        self.assertIn("SHA256", self.say("hash_text", "abc", ""))

    def test_lorem_ipsum(self):
        self.say("lorem_ipsum")
        thirty = self.copied[-1]  # 30 words are long enough to be copied
        self.assertTrue(thirty.startswith("Lorem ipsum dolor sit amet"))
        self.assertTrue(thirty.endswith("."))
        self.assertEqual(len(thirty.split()), 30)
        self.assertEqual(self.say("lorem_ipsum", "5"), "Lorem ipsum dolor sit amet.")
        self.assertEqual(len(self.say("lorem_ipsum", "0").split()), 1)
        self.assertEqual(len(self.say("lorem_ipsum", "-4").split()), 1)
        self.assertTrue(self.skills.lorem_ipsum("9999")["say"].endswith("The whole result is copied."))
        self.assertEqual(len(self.copied[-1].split()), 500)
        self.assertEqual(len(self.copied[-1].split()), len(self.copied[-1].rstrip(".").split()))
        for bad in ("abc", "nan"):
            with self.assertRaises(ValueError, msg=bad):
                self.tools["lorem_ipsum"].function(bad)
        self.assertIn("copied", self.say("lorem_ipsum", "inf"))


class AnswerTests(TextCase):
    def test_a_short_result_is_spoken_whole_and_not_copied(self):
        self.assertEqual(self.say("reverse_text", "x" * LONG), "x" * LONG)
        self.assertEqual(self.copied, [])

    def test_a_long_result_is_trimmed_and_copied_whole(self):
        text = "abc" * 200
        said = self.say("reverse_text", text)
        self.assertEqual(self.copied, [text[::-1]])
        self.assertTrue(said.endswith("... The whole result is copied."))
        self.assertLess(len(said), LONG + 40)

    def test_without_a_clipboard_a_long_result_is_spoken_in_part(self):
        tools = TextSkills().tools()
        text = "abc" * 200
        said = tools["reverse_text"].function(text)["say"]
        self.assertTrue(said.startswith(text[::-1][:200]))
        self.assertLessEqual(len(said), 320)

    def test_a_failing_clipboard_never_claims_the_result_was_copied(self):
        def broken(text):
            raise OSError("busy")

        tools = TextSkills(copy=broken).tools()
        said = tools["reverse_text"].function("abc" * 200)["say"]
        self.assertNotIn("is copied", said)
        self.assertIn("could not copy", said)

    def test_text_is_capped(self):
        said = self.skills.reverse_text("a" * (MAX_TEXT + 50_000))
        self.assertEqual(len(self.copied[-1]), MAX_TEXT)
        self.assertIn("copied", said["say"])


class OddInputTests(TextCase):
    def args_for(self, tool, value):
        fields = {}
        for field in tool.fields:
            if field in ("direction", "algorithm", "order", "case"):
                continue
            fields[field] = value
        return fields

    def test_every_tool_survives_odd_text(self):
        started = time.monotonic()
        for name, tool in self.tools.items():
            for value in ODD_TEXTS:
                for extra in ({}, {"direction": "decode"}, {"direction": "encode"}):
                    kwargs = self.args_for(tool, value)
                    if "direction" in tool.fields:
                        kwargs.update(extra)
                    if name == "change_case":
                        kwargs["case"] = "title"
                    try:
                        reply = run_with_timeout(lambda tool=tool, kwargs=kwargs: tool.function(**kwargs))
                    except ValueError:
                        continue
                    except AssertionError:
                        self.fail(f"{name} hung on {value[:20]!r}")
                    except Exception as error:  # noqa: BLE001
                        self.fail(f"{name}({value[:20]!r}, {extra}) raised {type(error).__name__}: {error}")
                    self.assertIsInstance(reply["say"], str)
                    self.assertIsInstance(reply["verified"], bool)
                    reply["say"].encode("utf-8")  # whatever is spoken or copied can be encoded
                    for text in self.copied:
                        text.encode("utf-8")
        self.assertLess(time.monotonic() - started, 150)

    def test_a_lone_surrogate_does_not_break_encoders(self):
        for name in ("base64_text", "url_encode_text", "hash_text", "morse_code", "json_check", "slugify"):
            try:
                reply = self.tools[name].function("\ud83d half an emoji")
            except ValueError:
                continue
            reply["say"].encode("utf-8")
        self.assertEqual(self.say("base64_text", "\ud83d"), base64.b64encode(b"?").decode())
        self.assertEqual(self.say("url_encode_text", "\ud83d"), "%3F")

    def test_none_where_text_is_expected(self):
        for name in ("anagram_check", "text_diff"):
            self.tools[name].function(None, None)
        for name, tool in self.tools.items():
            if "text" in tool.fields and name != "change_case":
                with self.assertRaises(ValueError, msg=name):
                    tool.function(None)


class ReviewFixTests(TextCase):
    def test_a_long_run_cannot_stall_the_email_finder(self):
        for text in ("a" * 50_000, "a" * 190_000, "a.b" * 60_000, "x@" * 90_000, "a@" + "b" * 100_000, "." * 190_000):
            started = time.monotonic()
            run_with_timeout(lambda text=text: self.tools["extract_emails"].function(text))
            self.assertLess(time.monotonic() - started, 1.5, text[:10])

    def test_emails_are_still_found_in_ordinary_sentences(self):
        said = self.say("extract_emails", "write to a.b+c@sub.example.com, or (x_y@z.io); not @home or me@ here")
        self.assertEqual(said, "2 email addresses: a.b+c@sub.example.com, x_y@z.io")

    def test_extract_numbers_keeps_dates_and_ranges_whole_and_has_no_stray_commas(self):
        self.assertEqual(
            self.say("extract_numbers", "3, 5 and 10.5, 1,234 and 2026-03-14 -7"),
            "6 numbers: 3, 5, 10.5, 1,234, 2026-03-14, -7",
        )
        self.assertEqual(self.say("extract_numbers", "pages 5-10 and 12/03/2026"), "2 numbers: 5-10, 12/03/2026")
        self.assertEqual(self.say("extract_numbers", "temp -4.5 then 6."), "2 numbers: -4.5, 6")
        self.assertEqual(self.say("extract_numbers", "1,2,3"), "3 numbers: 1, 2, 3")
        self.assertEqual(self.say("extract_numbers", "total: 1,000,000."), "1 number: 1,000,000")
        self.assertEqual(self.say("extract_numbers", "x-5"), "1 number: 5")  # the dash joins the word, it is not a sign
        for text in ("1" * 100_000, "1," * 50_000, "1-" * 50_000, "-" * 100_000, "1.1" * 50_000):
            started = time.monotonic()
            run_with_timeout(lambda text=text: self.tools["extract_numbers"].function(text))
            self.assertLess(time.monotonic() - started, 2)

    def test_morse_keeps_word_breaks_both_ways(self):
        self.assertEqual(self.say("morse_code", "hi there"), ".... .. / - .... . .-. .")
        self.assertEqual(self.say("morse_code", ".... .. / - .... . .-. ."), "hi there")
        self.assertEqual(self.say("morse_code", "hi   there\n you"), ".... .. / - .... . .-. . / -.-- --- ..-")
        sentence = "meet me at 9 pm"
        self.assertEqual(self.say("morse_code", self.say("morse_code", sentence)), sentence)

    def test_an_explicit_morse_direction_is_honoured(self):
        self.assertIn("nothing there I can write", self.refused("morse_code", "...", "encode"))  # dots are not letters
        self.assertEqual(self.say("morse_code", "...", "decode"), "s")
        self.assertEqual(self.say("morse_code", "...", ""), "s")  # no direction: dots and dashes mean Morse
        self.assertEqual(self.say("morse_code", "...", "Decode"), "s")
        self.assertEqual(self.say("morse_code", "sos", "encode"), "... --- ...")
        self.assertEqual(self.say("morse_code", "sos"), "... --- ...")

    def test_reply_fragments_are_short(self):
        big = "x" * 500_000
        said = self.say("text_diff", big, big + "y")
        self.assertLessEqual(len(said), 320)
        said = self.say("text_diff", "a " + big, "b " + big)
        self.assertLessEqual(len(said), 320)
        self.assertLessEqual(len(self.say("word_frequency", "z" * 200_000)), 320)
        self.assertLessEqual(len(self.say("palindrome_check", big)), 320)
        for name in self.tools:
            tool = self.tools[name]
            kwargs = {
                f: big for f in tool.fields if f not in ("direction", "algorithm", "order", "case", "words", "top")
            }
            if name == "change_case":
                kwargs["case"] = "upper"
            try:
                reply = tool.function(**kwargs)
            except ValueError:
                continue
            self.assertLessEqual(len(reply["say"]), 320, name)

    def test_counts_use_the_singular(self):
        self.assertEqual(self.say("sort_lines", "a"), "Sorted 1 line. a")
        self.assertEqual(self.say("number_lines", "a"), "Numbered 1 line. 1. a")
        self.assertEqual(self.say("dedupe_lines", "a\na"), "Removed 1 repeated line. a")
        self.assertEqual(self.say("extract_urls", "https://a.com"), "1 link: https://a.com")
        self.assertEqual(self.say("extract_numbers", "7"), "1 number: 7")


class ToolTableTests(TextCase):
    SAMPLE = {
        "change_case": ("upper", "abc"),
        "reverse_text": ("abc",),
        "slugify": ("A B",),
        "acronym_of": ("a b c",),
        "sort_lines": ("b\na",),
        "dedupe_lines": ("a\na",),
        "number_lines": ("a\nb",),
        "extract_emails": ("x@y.com",),
        "extract_urls": ("https://x.com",),
        "extract_numbers": ("1 2",),
        "word_frequency": ("aaa aaa bbb",),
        "palindrome_check": ("abba",),
        "anagram_check": ("ab", "ba"),
        "reading_time": ("one two",),
        "text_diff": ("a b", "a c"),
        "json_check": ("{}",),
        "nato_spell": ("ab",),
        "morse_code": ("sos",),
        "base64_text": ("hi",),
        "url_encode_text": ("a b",),
        "hash_text": ("hi",),
        "lorem_ipsum": ("4",),
    }

    def test_every_tool_is_called_once(self):
        self.assertEqual(set(self.SAMPLE), set(self.tools))
        for name, args in self.SAMPLE.items():
            reply = self.tools[name].function(*args)
            self.assertTrue(reply["verified"], f"{name}: {reply['say']}")
            self.assertTrue(reply["say"].strip(), name)

    def test_fields_and_required(self):
        for name, tool in self.tools.items():
            self.assertTrue(set(tool.required) <= set(tool.fields), name)
            self.assertFalse(tool.approval, name)
            tool.validate({field: "x" for field in tool.required})
            self.assertEqual(tuple(list(tool.fields)[: len(tool.required)]), tool.required, name)
        self.assertEqual(self.tools["change_case"].required, ("case",))
        self.assertEqual(self.tools["anagram_check"].required, ("first", "second"))
        self.assertEqual(self.tools["text_diff"].required, ("first", "second"))
        self.assertEqual(self.tools["reverse_text"].required, ())  # an empty call means the clipboard
        self.assertEqual(TextSkills.ACTIONS, set())

    def test_no_secret_is_logged_or_kept(self):
        self.say("hash_text", "my password is hunter2")
        self.say("base64_text", "my password is hunter2")
        self.assertEqual(self.copied, [])  # short results are never put on the clipboard


class TextRegexSanity(unittest.TestCase):
    def test_morse_codes_are_dots_and_dashes_only(self):
        for code in MORSE.values():
            self.assertRegex(code, r"^[.\-]{1,5}$")


if __name__ == "__main__":
    unittest.main()
