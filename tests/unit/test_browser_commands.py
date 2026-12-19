"""Spoken browsing and video control, by rules only."""
import unittest

from jarvis.agent.browser_commands import match_browser

URLS = {
    "open facebook": "https://facebook.com",
    "go to youtube music": "https://music.youtube.com",
    "open the spotify website": "https://open.spotify.com",
    "open web telegram": "https://web.telegram.org",
    "open outlook in the browser": "https://outlook.live.com",
    "search invoices on gmail": "https://mail.google.com/mail/u/0/#search/invoices",
    "search spotify for calm piano": "https://open.spotify.com/search/calm+piano",
    "find data engineer on linkedin.": "https://www.linkedin.com/search/results/all/?keywords=data+engineer",
}
KEYS = {
    "full screen the video": "f",
    "turn on captions": "c",
    "mute the video": "m",
    "skip forward 10 seconds": "l",
    "go back ten seconds": "j",
    "speed up the video": "shift+.",
    "play the next video on youtube": "shift+n",
    "reading mode": "f9",
    "close all tabs": "ctrl+shift+w",
    "search my tabs": "ctrl+shift+a",
    "clear browsing data": "ctrl+shift+delete",
}


class BrowserCommandTests(unittest.TestCase):
    def test_sites_and_searches_need_no_window(self):
        for phrase, url in URLS.items():
            with self.subTest(phrase=phrase):
                call = match_browser(phrase, None)
                self.assertEqual((call.name, call.arguments), ("open_url", {"url": url}))

    def test_keys_go_to_the_given_window(self):
        for phrase, key in KEYS.items():
            with self.subTest(phrase=phrase):
                call = match_browser(phrase, 7)
                self.assertEqual((call.name, call.arguments), ("press_key", {"handle": 7, "key": key}))
                self.assertIsNone(match_browser(phrase, None))

    def test_app_names_and_bare_words_are_left_alone(self):
        for phrase in ("open spotify", "open outlook", "go back", "mute", "full screen", "play", "skip",
                       "what is reading mode", "search for cats"):
            with self.subTest(phrase=phrase):
                self.assertIsNone(match_browser(phrase, 7))


if __name__ == "__main__":
    unittest.main()
