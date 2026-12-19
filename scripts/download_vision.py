"""Download the official Qwen vision GGUF pair and Windows CPU runtime."""
import hashlib
import json
import shutil
import urllib.request
import zipfile
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
MODEL_REPO = "Qwen/Qwen3-VL-2B-Instruct-GGUF"
FILES = ("Qwen3VL-2B-Instruct-Q4_K_M.gguf", "mmproj-Qwen3VL-2B-Instruct-Q8_0.gguf")


def request(url):
    return urllib.request.urlopen(urllib.request.Request(url, headers={"User-Agent": "Jarvis-Setup"}), timeout=90)


def metadata(url):
    with request(url) as response:
        return json.load(response)


def download(url, path, expected=None):
    if path.is_file() and expected and digest(path) == expected:
        print("Already verified:", path.name, flush=True)
        return
    path.parent.mkdir(parents=True, exist_ok=True)
    temporary = path.with_suffix(path.suffix + ".part")
    print("Downloading:", path.name, flush=True)
    with request(url) as response, temporary.open("wb") as output:
        shutil.copyfileobj(response, output, 1024 * 1024)
    if expected and digest(temporary) != expected:
        temporary.unlink()
        raise ValueError("Checksum mismatch: " + path.name)
    temporary.replace(path)


def digest(path):
    with path.open("rb") as stream:
        return hashlib.file_digest(stream, "sha256").hexdigest()


def main():
    info = metadata(f"https://huggingface.co/api/models/{MODEL_REPO}?blobs=true")
    entries = {item["rfilename"]: item for item in info["siblings"]}
    for name in FILES:
        sha = entries[name]["lfs"]["sha256"]
        download(f"https://huggingface.co/{MODEL_REPO}/resolve/main/{name}",
                 ROOT / "models/qwen3-vl-2b" / name, sha)
    releases = metadata("https://api.github.com/repos/ggml-org/llama.cpp/releases?per_page=15")
    release, asset = next((release, asset) for release in releases for asset in release["assets"]
                          if asset["name"].endswith("-bin-win-cpu-x64.zip"))
    archive = ROOT / ".runtime" / asset["name"]
    sha = asset.get("digest", "")
    download(asset["browser_download_url"], archive, sha.removeprefix("sha256:") or None)
    destination = ROOT / ".runtime/llama-cpp"
    destination.mkdir(parents=True, exist_ok=True)
    with zipfile.ZipFile(archive) as source:
        for member in source.infolist():
            if not (destination / member.filename).resolve().is_relative_to(destination.resolve()):
                raise ValueError("Unsafe runtime archive")
        source.extractall(destination)
    print("Runtime:", release["tag_name"], flush=True)


if __name__ == "__main__":
    main()
