import unittest

import numpy as np

from jarvis.agent.voice_commands import match_voice
from jarvis.voice.echo import EchoGuard, Gate
from jarvis.voice.state import VoiceState
from jarvis.voice.vad import NoiseFloor, is_speech, speech_ratio


class Clock:
    now = 100.0

    def __call__(self):
        return self.now


def pcm(amplitude, seconds=1.0):
    wave = np.random.default_rng(0).integers(-amplitude, amplitude + 1, int(16000 * seconds))
    return wave.astype(np.int16).tobytes()


class EchoTests(unittest.TestCase):
    def test_echo_window_and_fuzzy(self):
        clock = Clock()
        guard = EchoGuard(clock=clock)
        guard.remember("The weather today is sunny and warm")
        self.assertTrue(guard.is_echo("weather today is sunny"))
        self.assertTrue(guard.is_echo("the weather today is sunny and warm there"))
        self.assertFalse(guard.is_echo("open file explorer"))
        clock.now += 13
        self.assertFalse(guard.is_echo("the weather today is sunny and warm"))

    def test_speaking_tail(self):
        clock = Clock()
        guard = EchoGuard(clock=clock)
        guard.mark_speaking_start()
        self.assertTrue(guard.speaking)
        guard.mark_speaking_end()
        clock.now += 0.3
        self.assertTrue(guard.speaking)
        clock.now += 0.5
        self.assertFalse(guard.speaking)

    def test_gate(self):
        gate = Gate()
        for junk in ("you", "Thank you.", "okay", "Bye.", ""):
            self.assertFalse(gate.accept(junk), junk)
        self.assertTrue(gate.accept("stop"))
        self.assertTrue(gate.accept("open file explorer"))
        self.assertFalse(gate.accept("open file explorer", confidence=0.1))


class VadTests(unittest.TestCase):
    def test_noise_vs_speech(self):
        self.assertEqual(speech_ratio(pcm(30)), 0.0)
        self.assertGreater(speech_ratio(pcm(5000)), 0.9)
        floor = NoiseFloor()
        self.assertFalse(is_speech(pcm(30), floor=floor))
        self.assertTrue(is_speech(pcm(5000), floor=floor))
        self.assertEqual(speech_ratio(b""), 0.0)


class VoiceTests(unittest.TestCase):
    def test_matching(self):
        self.assertEqual(match_voice("Speak louder.").arguments, {"name": "volume", "change": "up"})
        self.assertEqual(match_voice("speak slower").arguments, {"name": "rate", "change": "down"})
        self.assertEqual(match_voice("stop listening").arguments, {"name": "listening", "change": "off"})
        self.assertEqual(match_voice("repeat that").name, "repeat_last")
        self.assertEqual(match_voice("what did you hear").name, "last_heard")
        self.assertIsNone(match_voice("open notepad"))

    def test_state_clamps(self):
        state = VoiceState(rate=290, volume=0.95)
        self.assertEqual(state.setting("rate", "up")["verified"], True)
        self.assertEqual(state.rate, 300)
        state.setting("volume", "up")
        self.assertEqual(state.volume, 1.0)
        for _ in range(20):
            state.setting("volume", "down")
        self.assertEqual(state.volume, 0.1)
        self.assertFalse(state.setting("bogus", "up")["verified"])
        state.last_reply, state.last_heard = "hello", "hi there"
        self.assertEqual(state.repeat()["say"], "hello")
        self.assertIn("hi there", state.heard()["say"])


if __name__ == "__main__":
    unittest.main()
