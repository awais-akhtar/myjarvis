import io
import threading
import time
import unittest
from pathlib import Path
from unittest.mock import patch

from jarvis import config
from jarvis.config import Settings
from jarvis.models.gateway import Model
from jarvis.models.http import stream_lines


class ModelStopAndStreaming(unittest.TestCase):
    def test_stop_abandons_a_blocking_request(self):
        model = Model(Settings(provider="ollama"))
        model.cancel_event = threading.Event()
        threading.Timer(0.1, model.cancel_event.set).start()
        with patch("jarvis.models.providers.ollama.post", side_effect=lambda *_: time.sleep(5)):
            began = time.monotonic()
            with self.assertRaises(InterruptedError):
                model.complete([{"role": "user", "content": "Hi"}], [{"name": "x", "parameters": {}}])
        self.assertLess(time.monotonic() - began, 2)

    def test_background_listener_does_not_replace_the_chat_one(self):
        model = Model(Settings(provider="ollama"))
        chat, seen = [], []
        model.on_delta = chat.append
        with patch("jarvis.models.providers.ollama.stream_lines",
                   side_effect=lambda url, headers, payload, on_content: on_content("a") or "a"):
            with model.streaming_to(None), patch("jarvis.models.providers.ollama.post",
                                                 return_value={"message": {"content": "quiet"}}):
                other = threading.Thread(target=lambda: model.complete([{"role": "user", "content": "b"}], []))
                other.start()
                other.join()
                self.assertEqual(model.complete([{"role": "user", "content": "c"}], []).text, "quiet")
            with model.streaming_to(seen.append):
                model.complete([{"role": "user", "content": "d"}], [])
        self.assertEqual((chat, seen), (["a"], ["a"]))

    def test_an_error_line_in_the_stream_is_reported(self):
        with patch("jarvis.models.http.urlopen", return_value=io.BytesIO(b'{"error":"model not found"}\n')), \
                self.assertRaisesRegex(RuntimeError, "model not found"):
                stream_lines("http://localhost", {}, {}, lambda _: None)

    def test_a_dropped_connection_is_a_readable_error(self):
        with patch("jarvis.models.http.urlopen", side_effect=ConnectionResetError("reset")), \
                self.assertRaisesRegex(RuntimeError, "unavailable"):
                stream_lines("http://localhost", {}, {}, lambda _: None)


class InstalledFolders(unittest.TestCase):
    def test_the_packaged_app_keeps_data_out_of_the_start_folder(self):
        with patch.object(config, "FROZEN", True), patch.object(config, "ROOT", Path("Z:/nowhere")), \
                patch.dict("os.environ", {"LOCALAPPDATA": "C:/Local"}, clear=False), \
                patch.dict("os.environ", {"JARVIS_DATA_DIR": ""}):
            self.assertEqual(config._data_dir(), Path("C:/Local").resolve() / "MyJarvis/data")
