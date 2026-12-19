"""Pictures for presentations: only free, real, relevant ones from Wikimedia's own server."""
import unittest
from unittest.mock import patch

from jarvis.agent.commands import match_command
from jarvis.agent.compose import compose_request
from jarvis.tools import images


def page(title, licence="CC BY-SA 4.0", url="https://upload.wikimedia.org/a.jpg", width=2000, height=1200,
         mime="image/jpeg", index=1):
    return {"title": f"File:{title}", "index": index, "imageinfo": [{
        "mime": mime, "width": width, "height": height, "thumburl": url,
        "extmetadata": {"LicenseShortName": {"value": licence}, "Artist": {"value": "<a href='x'>Sam</a>"}}}]}


class ChoosingTests(unittest.TestCase):
    def test_only_free_relevant_pictures_from_wikimedia_are_kept(self):
        rejected = [page("Water glass.jpg", licence="CC BY-NC 2.0"), page("Water logo.jpg"),
                    page("Water.svg", mime="image/svg+xml"), page("Water.jpg", url="https://evil.example/a.jpg"),
                    page("Water.jpg", url="http://upload.wikimedia.org/a.jpg"), page("Water.jpg", width=300),
                    page("Water.jpg", height=3000), page("Unrelated mountain.jpg")]
        self.assertEqual(images.candidates(rejected, ["water"]), [])

    def test_the_closest_title_comes_first_and_is_credited(self):
        found = images.candidates([page("Water.jpg", index=1), page("Drinking water.jpg", index=2)],
                                  ["drinking", "water"])
        self.assertEqual(found[0]["credit"], "Drinking water by Sam, CC BY-SA 4.0, via Wikimedia Commons")

    def test_a_failed_search_leaves_the_slide_without_a_picture(self):
        import requests
        with patch.object(images, "_search", side_effect=requests.ConnectionError):
            self.assertIsNone(images.find_picture("drinking water", None, set()))

    def test_the_request_says_whether_pictures_are_wanted(self):
        self.assertTrue(compose_request("make a presentation about water with images from the web").pictures)
        job = compose_request("make a presentation about water without images")
        self.assertEqual((job.pictures, job.topic), (False, "water"))
        self.assertEqual(compose_request("make a presentation about water").topic, "water")


if __name__ == "__main__":
    unittest.main()


class CitingTests(unittest.TestCase):
    def test_the_credit_names_the_licence_and_the_source_page(self):
        entry = page("Water.jpg")
        entry["imageinfo"][0]["descriptionurl"] = "https://commons.wikimedia.org/wiki/File:Water.jpg"
        credit = images.candidates([entry], ["water"])[0]["credit"]
        self.assertIn("CC BY-SA 4.0, via Wikimedia Commons. https://commons.wikimedia.org/", credit)

    def test_spoken_requests_for_sources_and_google_images(self):
        self.assertEqual(match_command("cite the pictures").name, "office_cite")
        self.assertEqual(match_command("where did these images come from?").name, "office_cite")
        call = match_command("google images of green tea")
        self.assertIn("tbs=il:cl&q=green+tea", call.arguments["url"])

    def test_the_thumbnail_server_is_accepted(self):
        entry = page("Water.jpg", url="https://thumb.wikimedia.org/w/a.jpg")
        self.assertEqual(len(images.candidates([entry], ["water"])), 1)
