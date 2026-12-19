"""The opt-in speech monitor stops playback and shuts down cleanly."""
import threading
import unittest
from unittest.mock import patch

from jarvis.voice.recognition import stop_requested
from jarvis.voice.synthesis import speak_interruptible


class VoiceInterruptTests(unittest.TestCase):
    def test_stop_word_alone_is_an_interrupt(self):
        self.assertTrue(stop_requested("stop"))
        self.assertTrue(stop_requested("Please stop speaking"))
        self.assertFalse(stop_requested("Jarvis, continue"))

    def test_spoken_stop_cancels_speech(self):
        stop = threading.Event()

        def listen(stop_event, _finished):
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
