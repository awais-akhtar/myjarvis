"""Managed, loopback-only llama.cpp runtime for Qwen3-VL."""
import atexit
import json
import os
import secrets
import socket
import subprocess
import threading
import time
from urllib.request import Request, urlopen

from ..config import LLAMA_SERVER, QWEN_MODEL, QWEN_PROJECTOR, vision_assets_available
from .http import post, stream_post
from .protocol import answer_prefix, decode_reply, format_messages, response_schema


class VisionModel:
    def __init__(self, cancel_event=None):
        self.cancel_event = cancel_event
        self.process = None
        self.port = None
        self.key = secrets.token_urlsafe(32)
        self.lock = threading.Lock()
        self.on_delta = None
        atexit.register(self.close)

    def close(self):
        if self.process and self.process.poll() is None:
            self.process.terminate()
            try:
                self.process.wait(timeout=5)
            except subprocess.TimeoutExpired:
                self.process.kill()
                self.process.wait()
        self.process = None

    def start(self):
        if self.process and self.process.poll() is None:
            return
        if not vision_assets_available():
            raise RuntimeError("Run scripts/download_vision.py to install Qwen3-VL")
        with socket.socket() as reservation:
            reservation.bind(("127.0.0.1", 0))
            self.port = reservation.getsockname()[1]
        args = [str(LLAMA_SERVER), "--model", str(QWEN_MODEL), "--mmproj", str(QWEN_PROJECTOR),
                "--host", "127.0.0.1", "--port", str(self.port), "--api-key", self.key,
                "--no-webui", "--ctx-size", "8192", "--threads", str(min(8, os.cpu_count() or 1)),
                "--n-gpu-layers", "0", "--no-mmproj-offload"]
        self.process = subprocess.Popen(args, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL,
                                        creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0))
        deadline = time.monotonic() + 180
        while time.monotonic() < deadline:
            if self.cancel_event and self.cancel_event.is_set():
                self.close()
                raise InterruptedError("Model startup stopped")
            if self.process.poll() is not None:
                raise RuntimeError(f"llama.cpp exited with code {self.process.returncode}")
            try:
                request = Request(f"http://127.0.0.1:{self.port}/health",
                                  headers={"Authorization": f"Bearer {self.key}"})
                with urlopen(request, timeout=1) as response:
                    if response.status == 200:
                        return
            except OSError:  # not listening yet
                pass
            time.sleep(0.25)
        self.close()
        raise RuntimeError("Timed out starting Qwen3-VL")

    def structured(self, messages, schema):
        """Use a task-specific response schema without the chat tool envelope or streaming."""
        with self.lock:
            self.start()
            response = self.request({
                "model": "qwen3-vl-2b", "messages": messages, "stream": False,
                "temperature": 0, "max_tokens": 512 if schema.get("type") == "array" else 160,
                "response_format": {"type": "json_schema", "json_schema": {
                    "name": "verification", "strict": True, "schema": schema}},
            }, timeout=60)
            return response["choices"][0]["message"]["content"]

    def complete(self, messages, tools):
        with self.lock:
            self.start()
            payload = {"model": "qwen3-vl-2b", "messages": format_messages(messages, tools),
                       "response_format": response_schema(tools), "temperature": 0.1,
                       "max_tokens": 512,
                       "stream": False}
            latest = ""

            def on_content(content):
                nonlocal latest
                prefix = answer_prefix(content)
                if prefix is not None and prefix != latest:
                    latest = prefix
                    self.on_delta(prefix)

            response = self.request(payload, timeout=300,
                                    on_content=on_content if self.on_delta else None)
            return decode_reply(response["choices"][0]["message"]["content"], tools)

    def request(self, payload, timeout, on_content=None):
        finished = threading.Event()

        def watch_cancel():
            while not finished.wait(0.1):
                if self.cancel_event and self.cancel_event.is_set():
                    self.close()
                    return

        watcher = threading.Thread(target=watch_cancel, daemon=True)
        watcher.start()
        try:
            url = f"http://127.0.0.1:{self.port}/v1/chat/completions"
            headers = {"Authorization": f"Bearer {self.key}"}
            if on_content:
                return stream_post(url, headers, payload, on_content, timeout=timeout)
            return post(url, headers, payload, timeout=timeout)
        except RuntimeError as error:
            if self.cancel_event and self.cancel_event.is_set():  # Stop closed the server under the request
                raise InterruptedError("Stopped") from error
            raise
        finally:
            finished.set()
            watcher.join(timeout=6)

    def _image_answer(self, image, prompt, *, structured=False):
        with self.lock:
            self.start()
            payload = {"model": "qwen3-vl-2b", "messages": [{"role": "user", "content": [
                {"type": "text", "text": prompt},
                {"type": "image_url", "image_url": {"url": "data:image/png;base64," + image}}]}],
                "temperature": 0, "max_tokens": 100 if structured else 180}
            if structured:
                payload["response_format"] = {"type": "json_object"}
            result = self.request(payload, timeout=180)
            return result["choices"][0]["message"]["content"].strip()

    def describe(self, image: str, prompt: str):
        return self._image_answer(image, prompt)

    def locate(self, image: str, label: str, width: int, height: int):
        """Ground a requested control in Qwen's normalized image coordinates."""
        prompt = (f"Locate the UI control labelled {label!r} in this screenshot. "
                  'Return JSON {"box":[left,top,right,bottom]} using coordinates normalized '
                  'to 0-1000. Return {"box":null} if it is not visible. '
                  "Use the bounding box of the control itself.")
        box = json.loads(self._image_answer(image, prompt, structured=True)).get("box")
        if isinstance(box, list):
            if (len(box) != 4 or
                    not all(type(v) in {int, float} and 0 <= v <= 1000 for v in box)):
                raise ValueError("The requested control could not be located")
            left, top, right, bottom = box
            if right <= left or bottom <= top:
                raise ValueError("Invalid visual bounding box")
            return round((left + right) * width / 2000), round((top + bottom) * height / 2000)
        raise ValueError("The requested control could not be located")
