"""Route completion requests to the configured provider."""
import contextlib
import os
import threading

from ..config import Settings
from .providers import anthropic, ollama, openai_compatible
from .types import Reply

LOCAL_PROVIDERS = {"llama", "qwen"}


class Model:
    """Keep provider-specific message formats outside the agent loop."""

    def __init__(self, settings: Settings):
        self.settings = settings
        self.cancel_event = None
        self.on_delta = None
        self._qwen = None
        self._direct = None
        self._direct_vision = None
        self._thread = threading.local()  # a per-thread listener, so background writing never takes over the chat's
        self._local_lock = threading.Lock()
        self._vision_lock = threading.Lock()
        if not settings.model or (settings.provider not in LOCAL_PROVIDERS and not settings.base_url):
            raise ValueError("Configure JARVIS_MODEL and JARVIS_BASE_URL")
        if settings.provider in {"openai", "anthropic"} and not settings.api_key:
            raise ValueError("Configure JARVIS_API_KEY for the cloud provider")

    @contextlib.contextmanager
    def streaming_to(self, on_text):
        """For this thread only, send partial replies to ``on_text`` (None for nowhere) instead of ``on_delta``."""
        previous = getattr(self._thread, "listener", None)
        self._thread.listener = (on_text,)
        try:
            yield
        finally:
            self._thread.listener = previous

    def _listener(self):
        override = getattr(self._thread, "listener", None)
        return override[0] if override else self.on_delta

    def complete(self, messages: list[dict], tools: list[dict]) -> Reply:
        provider = self.settings.provider
        on_delta = self._listener()
        if provider in LOCAL_PROVIDERS:
            with self._local_lock:  # the runtime holds one listener, set for the request it is answering
                if provider == "llama":
                    return self._complete_direct(messages, tools, on_delta)
                runtime = self.vision_runtime()
                runtime.on_delta = on_delta
                return runtime.complete(messages, tools)
        if provider == "anthropic":
            return self._interruptible(lambda: anthropic.complete(self.settings, messages, tools))
        if provider == "ollama":
            heard = on_delta and self._until_stopped(on_delta)
            return self._interruptible(lambda: ollama.complete(self.settings, messages, tools, heard))
        return self._interruptible(lambda: openai_compatible.complete(self.settings, messages, tools))

    def _until_stopped(self, on_delta):
        """Pass partial text on until Stop, then end the stream so the server stops writing too."""
        def heard(text):
            if self.cancel_event is not None and self.cancel_event.is_set():
                raise InterruptedError("Stopped")
            on_delta(text)

        return heard

    def _interruptible(self, call):
        """Run a blocking request so that Stop is honoured at once; an abandoned reply is discarded."""
        stop = self.cancel_event
        if stop is None:
            return call()
        if stop.is_set():
            raise InterruptedError("Stopped")
        finished, outcome = threading.Event(), {}

        def run():
            try:
                outcome["value"] = call()
            except BaseException as error:  # handed to the caller's thread
                outcome["error"] = error
            finally:
                finished.set()

        threading.Thread(target=run, daemon=True).start()
        while not finished.wait(0.05):
            if stop.is_set():
                raise InterruptedError("Stopped")
        if "error" in outcome:
            raise outcome["error"]
        return outcome["value"]

    def choose(self, messages: list[dict], schema: dict) -> str | None:
        """A schema-bound answer where the provider can give one; None means ask it with tools instead."""
        if self.settings.provider != "ollama":
            return None
        return self._interruptible(lambda: ollama.choose(self.settings, messages, schema))

    def warm_up(self) -> None:
        if self.settings.provider == "ollama":
            ollama.warm_up(self.settings)

    def vision_runtime(self):
        """Load local vision independently of the configured conversation provider."""
        with self._vision_lock:  # two threads must not start two llama.cpp servers
            if self._qwen is None:
                from .vision import VisionModel
                self._qwen = VisionModel(self.cancel_event)
        return self._qwen

    def _complete_direct(self, messages: list[dict], tools: list[dict], on_delta=None) -> Reply:
        from .direct import DirectModel
        if any(isinstance(m.get("content"), list) for m in messages):
            if not os.getenv("JARVIS_VISION_GGUF_PATH") or not os.getenv("JARVIS_VISION_PROJECTOR"):
                raise RuntimeError(
                    "Configure JARVIS_VISION_GGUF_PATH and JARVIS_VISION_PROJECTOR for screen vision")
            if self._direct_vision is None:
                self._direct_vision = DirectModel(self.settings.model, self.cancel_event, vision=True)
            self._direct_vision.on_delta = on_delta
            return self._direct_vision.complete(messages, tools)
        if self._direct is None:
            self._direct = DirectModel(self.settings.model, self.cancel_event)
        self._direct.on_delta = on_delta
        return self._direct.complete(messages, tools)
