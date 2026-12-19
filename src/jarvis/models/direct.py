"""In-process GGUF inference with a constrained tool-request protocol."""
import json
import os
import re
import threading
from pathlib import Path

from . import hardware
from .protocol import answer_prefix, decode_reply, format_messages


def resolve_gguf(model: str) -> Path:
    configured = os.getenv("JARVIS_GGUF_PATH", "").strip()
    if configured:
        path = Path(configured).expanduser().resolve()
    else:
        if not re.fullmatch(r"[a-zA-Z0-9_.-]+(?::[a-zA-Z0-9_.-]+)?", model):
            raise ValueError("Set JARVIS_GGUF_PATH for this model name")
        name, _, tag = model.partition(":")
        root = Path(os.getenv("OLLAMA_MODELS", str(Path.home() / ".ollama/models")))
        manifest = root / "manifests/registry.ollama.ai/library" / name / (tag or "latest")
        if not manifest.is_file():
            raise FileNotFoundError("Set JARVIS_GGUF_PATH to a local GGUF model file")
        layers = json.loads(manifest.read_text(encoding="utf-8"))["layers"]
        layer = next((x for x in layers if x["mediaType"] == "application/vnd.ollama.image.model"), None)
        digest = layer["digest"] if layer else ""
        if not re.fullmatch(r"sha256:[0-9a-f]{64}", digest):
            raise ValueError("The model manifest has no valid weight layer")
        path = root / "blobs" / digest.replace(":", "-")
    with path.open("rb") as stream:
        if stream.read(4) != b"GGUF":
            raise ValueError("The configured model is not a GGUF file")
    return path


class DirectModel:
    def __init__(self, model: str, cancel_event=None, vision=False):
        self.name = model
        self.cancel_event = cancel_event
        self.vision = vision
        self.lock = threading.Lock()
        self.engine = None
        self.on_delta = None

    def complete(self, messages, tools):
        with self.lock:
            if self.engine is None:
                try:
                    from llama_cpp import Llama
                except ImportError as exc:
                    raise RuntimeError("Install the local extra to use direct GGUF inference") from exc
                extra = {}
                if self.vision:
                    from llama_cpp.llama_chat_format import Qwen25VLChatHandler
                    model_path = Path(os.environ["JARVIS_VISION_GGUF_PATH"]).resolve(strict=True)
                    extra["chat_handler"] = Qwen25VLChatHandler(
                        clip_model_path=os.environ["JARVIS_VISION_PROJECTOR"], verbose=False)
                else:
                    model_path = resolve_gguf(self.name)
                self.engine = Llama(
                    model_path=str(model_path), n_ctx=8192,
                    n_threads=hardware.cpu_threads(), n_batch=hardware.batch_size(),
                    n_gpu_layers=int(os.getenv("JARVIS_GPU_LAYERS", "0")),
                    use_mmap=True, verbose=False, **extra)
            if not self.vision and any(isinstance(m.get("content"), list) for m in messages):
                raise RuntimeError("This GGUF backend supports text only. Use UI Automation or a vision provider.")
            formatted = format_messages(messages, tools)
            # Reserve space for generation and retain the most recent turns.
            while len(formatted) > 3 and sum(len(self.engine.tokenize(
                    (m["content"] if isinstance(m["content"], str) else "[image]").encode()))
                                              for m in formatted) > 6500:
                del formatted[2]
            kwargs = {}
            if self.cancel_event:
                from llama_cpp import LogitsProcessorList

                def stop_on_cancel(tokens, scores):
                    if self.cancel_event.is_set():
                        scores[:] = float("-inf")
                        scores[self.engine.token_eos()] = 0
                    return scores

                kwargs["logits_processor"] = LogitsProcessorList([stop_on_cancel])
            result = self.engine.create_chat_completion(
                messages=formatted, response_format={"type": "json_object"},
                max_tokens=768,
                temperature=0.1, stream=bool(self.on_delta), **kwargs)
            if self.on_delta:
                parts = []
                latest = ""
                for chunk in result:
                    part = (chunk.get("choices") or [{}])[0].get("delta", {}).get("content") or ""
                    if not part:
                        continue
                    parts.append(part)
                    prefix = answer_prefix("".join(parts))
                    if prefix is not None and prefix != latest:
                        latest = prefix
                        self.on_delta(prefix)
                content = "".join(parts)
            else:
                content = result["choices"][0]["message"]["content"]
            return decode_reply(content, tools)
