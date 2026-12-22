"""The opt-in speech monitor stops playback and shuts down cleanly."""
import threading
import unittest
from unittest.mock import MagicMock, patch

from jarvis.voice.recognition import BLOCK, listen_for, stop_requested
from jarvis.voice.synthesis import speak_interruptible


class VoiceInterruptTests(unittest.TestCase):
    def test_natural_pause_keeps_a_long_turn_and_bounds_silent_preroll(self):
        import numpy as np

        # A long turn receives one extra block at the default pause setting.
        scores = iter([0] * 90 + [1] * 80 + [0] * 7)
        audio = MagicMock()
        stream = audio.RawInputStream.return_value.__enter__.return_value
        stream.read.return_value = (bytes(BLOCK * 2), False)
        vad = MagicMock()
        vad.get_vad_model.return_value.side_effect = lambda _: np.array([next(scores)])
        states = []
        with patch.dict("sys.modules", {"sounddevice": audio, "faster_whisper.vad": vad}), \
                patch("jarvis.voice.recognition.transcribe_pcm", return_value="Long question") as decode:
            self.assertEqual(listen_for("", threading.Event(), progress=states.append), "Long question")
        self.assertEqual(states, ["Listening", "Hearing you", "Transcribing"])
        self.assertEqual(len(decode.call_args.args[0]), (8 + 79 + 7) * BLOCK * 2)
        self.assertEqual(stream.read.call_count, 177)

    def test_stop_word_alone_is_an_interrupt(self):
        self.assertTrue(stop_requested("stop"))
        self.assertTrue(stop_requested("Please stop speaking"))
        self.assertFalse(stop_requested("Jarvis, continue"))

    def test_spoken_stop_cancels_speech(self):
        stop = threading.Event()

        def listen(stop_event, _finished, _correction=None):
            stop_event.set()

        def speak(_text, stop_event):
            self.assertTrue(stop_event.wait(1))

        with patch("jarvis.voice.recognition.listen_for_interrupt", side_effect=listen), \
             patch("jarvis.voice.synthesis.speak", side_effect=speak):
            speak_interruptible("Hello", stop)
        self.assertTrue(stop.is_set())

    def test_reply_containing_the_stop_word_does_not_listen_to_itself(self):
        with patch("jarvis.voice.recognition.listen_for_interrupt") as listen, \
             patch("jarvis.voice.synthesis.speak") as speak:
            speak_interruptible("The bus will stop at noon", threading.Event())
        listen.assert_not_called()
        speak.assert_called_once()
