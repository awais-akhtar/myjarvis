"""Route completion requests to the configured provider."""
import os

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
        if not settings.model or (settings.provider not in LOCAL_PROVIDERS and not settings.base_url):
            raise ValueError("Configure JARVIS_MODEL and JARVIS_BASE_URL")
        if settings.provider in {"openai", "anthropic"} and not settings.api_key:
            raise ValueError("Configure JARVIS_API_KEY for the cloud provider")

    def complete(self, messages: list[dict], tools: list[dict]) -> Reply:
        provider = self.settings.provider
        if provider == "qwen":
            return self.vision_runtime().complete(messages, tools)
        if provider == "llama":
            return self._complete_direct(messages, tools)
        if provider == "anthropic":
            return anthropic.complete(self.settings, messages, tools)
        if provider == "ollama":
            return ollama.complete(self.settings, messages, tools)
        return openai_compatible.complete(self.settings, messages, tools)

    def vision_runtime(self):
        """Load local vision independently of the configured conversation provider."""
        if self._qwen is None:
            from .vision import VisionModel
            self._qwen = VisionModel(self.cancel_event)
        self._qwen.on_delta = self.on_delta
        return self._qwen

    def _complete_direct(self, messages: list[dict], tools: list[dict]) -> Reply:
        from .direct import DirectModel
        if any(isinstance(m.get("content"), list) for m in messages):
            if not os.getenv("JARVIS_VISION_GGUF_PATH") or not os.getenv("JARVIS_VISION_PROJECTOR"):
                raise RuntimeError(
                    "Configure JARVIS_VISION_GGUF_PATH and JARVIS_VISION_PROJECTOR for screen vision")
            if self._direct_vision is None:
                self._direct_vision = DirectModel(self.settings.model, self.cancel_event, vision=True)
            self._direct_vision.on_delta = self.on_delta
            return self._direct_vision.complete(messages, tools)
        if self._direct is None:
            self._direct = DirectModel(self.settings.model, self.cancel_event)
        self._direct.on_delta = self.on_delta
        return self._direct.complete(messages, tools)
