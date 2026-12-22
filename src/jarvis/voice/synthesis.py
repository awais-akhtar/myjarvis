"""Text-to-speech through the Windows speech services, with local playback."""
import contextlib
import io
import json
import os
import shutil
import subprocess
import tempfile
import threading
import time
import wave
from pathlib import Path

MAX_SYNTHESIS_CHARS = 5_000
SYNTHESIS_TIMEOUT_SECONDS = 60
_SYSTEM_SPEECH_SCRIPT = r"""
$ErrorActionPreference = 'Stop'
Add-Type -AssemblyName System.Speech
$request = [Console]::In.ReadToEnd() | ConvertFrom-Json
$synth = New-Object System.Speech.Synthesis.SpeechSynthesizer
try {
  $requested = [string]$request.voice
  $voices = @($synth.GetInstalledVoices() | ForEach-Object { $_.VoiceInfo.Name })
  $selected = $null
  if ($requested -eq 'male') { $selected = $voices | Where-Object { $_ -match 'George|David|Mark' } | Select-Object -First 1 }
  elseif ($requested -eq 'female') { $selected = $voices | Where-Object { $_ -match 'Zira|Hazel|Susan' } | Select-Object -First 1 }
  elseif ($requested -and $requested -notin @('default', 'local-script')) { $selected = $voices | Where-Object { $_ -eq $requested } | Select-Object -First 1 }
  if (-not $voices.Count) { throw 'No installed System.Speech voices are available.' }
  if ($requested -and $requested -notin @('default', 'local-script') -and -not $selected) {
    throw "The requested local speech voice '$requested' is unavailable."
  }
  if ($selected) { $synth.SelectVoice([string]$selected) }
  $synth.Rate = [int]$request.rate
  $synth.Volume = [int]$request.volume
  $synth.SetOutputToWaveFile($env:JARVIS_TTS_OUTPUT)
  $synth.Speak([string]$request.text)
} finally { $synth.Dispose() }
"""
_SAPI_COM_SCRIPT = r"""
$ErrorActionPreference = 'Stop'
$request = [Console]::In.ReadToEnd() | ConvertFrom-Json
$voice = New-Object -ComObject SAPI.SpVoice
$stream = New-Object -ComObject SAPI.SpFileStream
try {
  $requested = [string]$request.voice
  if ($requested -and $requested -notin @('default', 'local-script')) {
    $tokens = $voice.GetVoices()
    $selected = $null
    for ($i = 0; $i -lt $tokens.Count; $i++) {
      $token = $tokens.Item($i)
      $name = $token.GetDescription()
      if (($requested -eq 'male' -and $name -match 'George|David|Mark') -or
          ($requested -eq 'female' -and $name -match 'Zira|Hazel|Susan') -or
          ($requested -notin @('male', 'female') -and $name -eq $requested)) {
        $selected = $token
        break
      }
    }
    if (-not $selected) { throw "The requested local speech voice '$requested' is unavailable." }
    $voice.Voice = $selected
  }
  $voice.Rate = [int]$request.rate
  $voice.Volume = [int]$request.volume
  $stream.Open($env:JARVIS_TTS_OUTPUT, 3, $false)
  try {
    $voice.AudioOutputStream = $stream
    [void]$voice.Speak([string]$request.text)
  } finally { $stream.Close() }
} finally {
  [void][Runtime.InteropServices.Marshal]::ReleaseComObject($stream)
  [void][Runtime.InteropServices.Marshal]::ReleaseComObject($voice)
}
"""


_state = None  # the VoiceState holding the spoken "faster" and "quieter" settings


def use(state) -> None:
    """Make later speech follow ``state``'s rate (words per minute) and volume (0.1 to 1.0)."""
    global _state
    _state = state


def _delivery() -> dict:
    """The speech engines take a rate of -10 to 10 (0 is about 175 words a minute) and a volume of 0 to 100."""
    if _state is None:
        return {"rate": 0, "volume": 100}
    return {"rate": max(-10, min(10, round((_state.rate - 175) / 25))),
            "volume": max(0, min(100, round(_state.volume * 100)))}


def _powershell() -> str:
    executable = shutil.which("powershell.exe")
    if not executable:
        raise RuntimeError("Speech output requires Windows PowerShell")
    return executable


def _run_script(script: str, request: str, output: Path, environment: dict):
    return subprocess.run(
        [_powershell(), "-NoLogo", "-NoProfile", "-NonInteractive", "-Command", script],
        input=request, text=True, encoding="utf-8", errors="replace", capture_output=True,
        timeout=SYNTHESIS_TIMEOUT_SECONDS, cwd=output.parent, env=environment, check=False)


def _validated_wav(audio: bytes) -> float:
    """Return the duration of a non-empty, non-silent WAV file."""
    try:
        with wave.open(io.BytesIO(audio), "rb") as reader:
            if reader.getnframes() <= 0 or reader.getframerate() <= 0:
                raise RuntimeError("The local speech engine returned an empty WAV file.")
            duration = reader.getnframes() / reader.getframerate()
            frames = reader.readframes(reader.getnframes())
    except (wave.Error, EOFError) as exc:
        raise RuntimeError(f"The local speech engine returned an invalid WAV file: {exc}") from exc
    if not any(frames):
        raise RuntimeError("The local speech engine returned silent audio.")
    return duration


def synthesize(text: str, voice: str = "default") -> tuple[bytes, float]:
    """Render text to WAV audio; return the bytes and the duration in seconds."""
    cleaned = str(text or "").strip()
    if not cleaned:
        raise ValueError("Text is required for speech synthesis.")
    if len(cleaned) > MAX_SYNTHESIS_CHARS:
        raise ValueError(f"Speech text exceeds the {MAX_SYNTHESIS_CHARS}-character limit.")
    request = json.dumps({"text": cleaned, "voice": voice, **_delivery()}, ensure_ascii=True)
    with tempfile.TemporaryDirectory(prefix="jarvis-tts-") as directory:
        output = Path(directory) / "speech.wav"
        environment = {**os.environ, "JARVIS_TTS_OUTPUT": str(output)}
        try:
            completed = _run_script(_SYSTEM_SPEECH_SCRIPT, request, output, environment)
            if completed.returncode != 0:
                # System.Speech and SAPI list different voices; fall back to native SAPI.
                output.unlink(missing_ok=True)
                completed = _run_script(_SAPI_COM_SCRIPT, request, output, environment)
        except (OSError, subprocess.TimeoutExpired) as exc:
            raise RuntimeError(f"Windows local speech synthesis failed: {exc}") from exc
        if completed.returncode != 0:
            detail = completed.stderr.strip()[-1000:] or completed.stdout.strip()[-1000:]
            raise RuntimeError(f"Windows local speech synthesis failed: {detail or 'PowerShell returned an error.'}")
        if not output.is_file():
            raise RuntimeError("Windows local speech synthesis did not create a WAV file.")
        audio = output.read_bytes()
    return audio, _validated_wav(audio)


def speak(text: str, stop_event=None) -> None:
    """Speak text aloud, returning early when ``stop_event`` is set."""
    if os.name != "nt":
        raise RuntimeError("Speech output requires Windows")
    import winsound
    audio, duration = synthesize(text[:MAX_SYNTHESIS_CHARS])
    if stop_event and stop_event.is_set():
        return
    with tempfile.TemporaryDirectory() as directory:
        path = Path(directory) / "speech.wav"
        path.write_bytes(audio)
        winsound.PlaySound(str(path), winsound.SND_FILENAME | winsound.SND_ASYNC | winsound.SND_NODEFAULT)
        try:
            deadline = time.monotonic() + duration
            while time.monotonic() < deadline and not (stop_event and stop_event.is_set()):
                time.sleep(0.05)
        finally:
            winsound.PlaySound(None, 0)


def speak_interruptible(text: str, stop_event, on_stop=None) -> None:
    """Speak while listening for a spoken stop, unless the reply itself would trigger it through the speakers."""
    from .recognition import stop_requested

    if stop_requested(text):
        speak(text, stop_event)
        return

    with monitor_stop(stop_event, on_stop):
        speak(text, stop_event)


@contextlib.contextmanager
def monitor_stop(stop_event, on_stop=None, on_correction=None):
    """Share the same interrupt listener across spoken replies and command execution."""
    from .recognition import listen_for_interrupt
    finished = threading.Event()

    def monitor():
        with contextlib.suppress(OSError, RuntimeError, ImportError):
            transcript = listen_for_interrupt(stop_event, finished, on_correction)
            if transcript and on_stop:
                on_stop(transcript)

    listener = threading.Thread(target=monitor, daemon=True)
    listener.start()
    try:
        yield
    finally:
        finished.set()
        listener.join(timeout=0.5)
