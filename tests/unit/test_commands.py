import unittest

from jarvis.agent.commands import match_command, match_window_command


class CommandMatchingTests(unittest.TestCase):
    def test_open_takes_only_a_short_application_name(self):
        self.assertEqual(match_command("open Word").arguments, {"app": "Word"})
        self.assertIsNone(match_command("Open Word, type 'hi', then save it"))
        self.assertIsNone(match_command("open notepad and type hello"))

    def test_typing_accepts_a_described_destination(self):
        for text in ("type 'hi'", "type the sentence 'hi' into the new document", "Type the text 'hi' in Word"):
            call = match_window_command(text, 7)
            self.assertEqual((call.name, call.arguments["text"], call.arguments["handle"]), ("input_action", "hi", 7))

    def test_save_as_routes_to_the_document_tool(self):
        call = match_window_command("save it as notes/today.docx", 7)
        self.assertEqual((call.name, call.arguments), ("save_document", {"handle": 7, "path": "notes/today.docx"}))

    def test_saving_page_text_needs_no_window(self):
        call = match_command("save the text of https://example.com/a?b=1 as notes/page.txt")
        self.assertEqual((call.name, call.arguments),
                         ("save_page_text", {"url": "https://example.com/a?b=1", "path": "notes/page.txt"}))

    def test_press_routes_known_keys_only(self):
        self.assertEqual(match_window_command("press ctrl+enter", 7).arguments, {"handle": 7, "key": "ctrl+enter"})
        self.assertIsNone(match_window_command("press alt+f4", 7))

    def test_window_commands_need_a_target_window(self):
        self.assertIsNone(match_window_command("save it as today.docx", None))

    def test_media_and_settings_requests_route_to_existing_tools(self):
        self.assertEqual(match_command("open sound settings").arguments, {"page": "sound"})
        self.assertEqual(match_command("next track").arguments, {"key": "nexttrack"})
        self.assertEqual(match_command("pause music").name, "media_key")

    def test_workspace_file_listing_can_name_a_folder(self):
        call = match_command("list files in 'reports'")
        self.assertEqual((call.name, call.arguments), ("list_files", {"path": "reports"}))


if __name__ == "__main__":
    unittest.main()
