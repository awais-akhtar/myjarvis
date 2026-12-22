"""Runtime configuration and installed asset locations."""
import contextlib
import os
import sys
from dataclasses import dataclass, field
from pathlib import Path

FROZEN = bool(getattr(sys, "frozen", False))  # the packaged Jarvis.exe
ROOT = Path(sys.executable).resolve().parent if FROZEN else Path(__file__).resolve().parents[2]
QWEN_MODEL = ROOT / "models/qwen3-vl-2b/Qwen3VL-2B-Instruct-Q4_K_M.gguf"
QWEN_PROJECTOR = ROOT / "models/qwen3-vl-2b/mmproj-Qwen3VL-2B-Instruct-Q8_0.gguf"
LLAMA_SERVER = ROOT / ".runtime/llama-cpp/llama-server.exe"
VOSK_MODEL = ROOT / "models/vosk-model-small-en-us-0.15"
WHISPER_MODEL = ROOT / "models/whisper-small-en"

# Provider name -> (default model, default base URL).
PROVIDER_DEFAULTS = {
    "qwen": ("qwen3-vl-2b", ""),
    "llama": ("phi4-mini", ""),
    "ollama": ("phi4-mini", "http://localhost:11434"),
    "openai": ("gpt-4o-mini", "https://api.openai.com/v1"),
    "anthropic": ("claude-sonnet-5-5", "https://api.anthropic.com/v1"),
    "compatible": ("", ""),
}
MAX_STEPS_LIMIT = 100


def vision_assets_available() -> bool:
    return all(path.is_file() for path in (QWEN_MODEL, QWEN_PROJECTOR, LLAMA_SERVER))


def ollama_has(model: str, url: str = PROVIDER_DEFAULTS["ollama"][1]) -> bool:
    """Whether a running Ollama server already holds ``model``; a missing or slow server counts as no."""
    import json
    import urllib.request
    try:
        with urllib.request.urlopen(url.rstrip("/").removesuffix("/v1") + "/api/tags", timeout=0.7) as response:  # noqa: S310 - local URL
            names = [item.get("name", "") for item in json.load(response).get("models", [])]
    except (OSError, ValueError):
        return False
    return any(name == model or name.startswith(model + ":") for name in names)


def default_provider() -> str:
    """The cheapest capable local brain: phi4-mini through Ollama if present, else Qwen, else a direct GGUF."""
    if (_data_dir() / "prefer-qwen").is_file() and vision_assets_available():
        return "qwen"
    if ollama_has(PROVIDER_DEFAULTS["ollama"][0], os.getenv("JARVIS_BASE_URL", PROVIDER_DEFAULTS["ollama"][1])):
        return "ollama"
    return "qwen" if vision_assets_available() else "llama"


def _data_dir() -> Path:
    if configured := os.getenv("JARVIS_DATA_DIR"):
        return Path(configured).resolve()
    if not FROZEN:
        return (Path.cwd() / ".jarvis").resolve()
    # The installed app can be started from any folder. Data already kept beside it stays in use.
    beside = ROOT / ".jarvis"
    if beside.is_dir():
        return beside
    return Path(os.getenv("LOCALAPPDATA") or Path.home() / "AppData/Local").resolve() / "MyJarvis/data"


def _workspace() -> Path:
    if configured := os.getenv("JARVIS_WORKSPACE"):
        return Path(configured).resolve()
    if not FROZEN:
        return Path.cwd().resolve()
    # Never the program folder or whatever folder a shortcut happened to start in.
    documents = Path.home() / "Documents"
    folder = (documents if documents.is_dir() else Path.home()) / "Jarvis"
    with contextlib.suppress(OSError):
        folder.mkdir(exist_ok=True)
    return folder.resolve()


def _escalation(steps: int) -> "Settings | None":
    """The optional second model, configured with JARVIS_ESCALATION_* variables. Unset means nothing leaves the PC."""
    provider = os.getenv("JARVIS_ESCALATION_PROVIDER", "")
    if not provider:
        return None
    if provider not in PROVIDER_DEFAULTS or provider in {"qwen", "llama"}:
        raise ValueError("JARVIS_ESCALATION_PROVIDER must be ollama, openai, anthropic or compatible")
    model, url = PROVIDER_DEFAULTS[provider]
    return Settings(provider, os.getenv("JARVIS_ESCALATION_MODEL", model),
                    os.getenv("JARVIS_ESCALATION_BASE_URL", url).rstrip("/"),
                    os.getenv("JARVIS_ESCALATION_API_KEY", ""), _data_dir(), _workspace(), steps, True)


@dataclass(frozen=True)
class Settings:
    provider: str = "llama"
    model: str = "phi4-mini"
    base_url: str = "http://localhost:11434"
    api_key: str = ""
    data_dir: Path = field(default_factory=_data_dir)
    workspace: Path = field(default_factory=_workspace)
    max_steps: int = 12
    planning: bool = False
    escalation: "Settings | None" = None  # a larger, usually cloud, model that is asked only after the local one fails
    pointer: bool = True  # show the mouse gliding to each control Jarvis acts on, with a click ripple
    takeover: bool = True  # moving the mouse or pressing Escape twice takes control back from Jarvis at once
    countdown: int = 3  # seconds to change your mind before a send or a permanent delete; 0 turns it off

    @classmethod
    def load(cls) -> "Settings":
        provider = os.getenv("JARVIS_PROVIDER") or default_provider()
        if provider not in PROVIDER_DEFAULTS:
            raise ValueError("Unsupported JARVIS_PROVIDER")
        model, url = PROVIDER_DEFAULTS[provider]
        steps = int(os.getenv("JARVIS_MAX_STEPS", "12"))
        if not 1 <= steps <= MAX_STEPS_LIMIT:
            raise ValueError(f"JARVIS_MAX_STEPS must be between 1 and {MAX_STEPS_LIMIT}")
        return cls(provider, os.getenv("JARVIS_MODEL", model),
                   os.getenv("JARVIS_BASE_URL", url).rstrip("/"),
                   os.getenv("JARVIS_API_KEY", ""), _data_dir(), _workspace(), steps,
                   os.getenv("JARVIS_PLANNING", "1").lower() in {"1", "on", "true"}, _escalation(steps),
                   pointer=os.getenv("JARVIS_POINTER", "1").lower() not in {"0", "off", "false"},
                   takeover=os.getenv("JARVIS_TAKEOVER", "1").lower() not in {"0", "off", "false"},
                   countdown=max(0, min(10, int(os.getenv("JARVIS_COUNTDOWN", "3")))))
