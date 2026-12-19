"""Cited research from Wikipedia: only real articles, only https, a source for every statement."""
import unittest
from unittest.mock import MagicMock, patch

from jarvis.agent.research_commands import match_research, outline_prompt
from jarvis.tools import research


def page(title, extract="Solar power is energy from the sun. It is widely used.", index=1,
         url="https://en.wikipedia.org/wiki/Solar_power", when="2026-11-02T10:00:00Z"):
    return {"title": title, "extract": extract, "index": index, "fullurl": url, "revisions": [{"timestamp": when}]}


class SourceTests(unittest.TestCase):
    def test_each_source_carries_link_licence_and_revision_date(self):
        (source,) = research.sources_from([page("Solar power")])
        self.assertEqual((source["url"], source["licence"], source["revised"]),
                         ("https://en.wikipedia.org/wiki/Solar_power", "CC BY-SA 4.0", "2026-11-02"))

    def test_unusable_pages_are_dropped(self):
        pages = [page("Empty", extract="  "), page("Solar (disambiguation)", extract="Solar may refer to:"),
                 page("Elsewhere", url="https://evil.example/wiki/x"),
                 page("Plain http", url="http://en.wikipedia.org/wiki/x"),
                 page("Lookalike", url="https://en.wikipedia.org.evil.example/wiki/x")]
        self.assertEqual(research.sources_from(pages), [])

    def test_best_match_comes_first_and_long_text_ends_on_a_sentence(self):
        long = "A fact stated here. " * 80
        found = research.sources_from([page("Second", index=2), page("First", extract=long, index=1)])
        self.assertEqual([s["title"] for s in found], ["First", "Second"])
        self.assertLessEqual(len(found[0]["extract"]), research.MAX_EXTRACT)
        self.assertTrue(found[0]["extract"].endswith("."))


class ResearchTests(unittest.TestCase):
    def test_a_topic_is_researched_and_cited(self):
        with patch.object(research, "_get", return_value={"query": {"pages": [page("Solar power")]}}) as get:
            result = research.research("  solar power? ", limit=3)
        params = get.call_args.args[0]
        self.assertEqual(params["gsrsearch"], "solar power")
        self.assertNotIn("awais", str(params).lower())
        self.assertIn("[1] Solar power - https://en.wikipedia.org/wiki/Solar_power (CC BY-SA 4.0, revised 2026-11-02)",
                      result["say"])

    def test_nothing_found_is_said_plainly(self):
        with patch.object(research, "_get", return_value={"query": {"pages": []}}):
            self.assertEqual(research.research("zzqx")["sources"], [])

    def test_a_network_failure_is_explained(self):
        import requests
        with patch.object(research, "_get", side_effect=requests.ConnectionError("down")), \
                self.assertRaisesRegex(RuntimeError, "did not answer"):
            research.research("solar power")

    def test_empty_and_huge_topics_are_refused_before_any_request(self):
        with patch.object(research, "_get") as get:
            for topic in ("", "   ", "x" * 500):
                with self.assertRaises(ValueError):
                    research.research(topic)
        get.assert_not_called()

    def test_a_rate_limit_is_waited_out_once(self):
        limited, fine = MagicMock(status_code=429, headers={"Retry-After": "3"}), MagicMock(status_code=200)
        fine.json.return_value = {"ok": True}
        with patch("requests.get", side_effect=[limited, fine]) as get, patch("time.sleep") as sleep:
            self.assertEqual(research._get({}), {"ok": True})
        self.assertEqual(get.call_count, 2)
        sleep.assert_called_once_with(3)
        self.assertNotIn("@", research.AGENT["User-Agent"])


class CommandTests(unittest.TestCase):
    def test_spoken_requests(self):
        for said, topic in (("research solar power", "solar power"), ("look up the Roman Empire", "the Roman Empire"),
                            ("what does Wikipedia say about bees?", "bees"),
                            ("search Wikipedia for green tea", "green tea")):
            with self.subTest(said=said):
                call = match_research(said)
                self.assertEqual((call.name, call.arguments), ("research", {"topic": topic}))

    def test_file_requests_are_left_to_the_builders(self):
        self.assertIsNone(match_research("research solar power and make a presentation"))
        self.assertIsNone(match_research("open Chrome"))

    def test_the_prompt_confines_the_model_to_the_sources(self):
        (source,) = research.sources_from([page("Solar power")])
        prompt = outline_prompt("solar power", [source], "document", 4)
        for part in ("ONLY the numbered sources", '"source"', "[1] Solar power",
                     "https://en.wikipedia.org/wiki/Solar_power", '"sections"'):
            self.assertIn(part, prompt)
        with self.assertRaises(ValueError):
            outline_prompt("x", [source], "poster")


if __name__ == "__main__":
    unittest.main()
