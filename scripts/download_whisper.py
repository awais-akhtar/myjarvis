"""Download the local English Whisper model used for voice commands."""
from huggingface_hub import snapshot_download

from jarvis.config import WHISPER_MODEL

if __name__ == "__main__":
    destination = WHISPER_MODEL
    snapshot_download(
        "Systran/faster-whisper-small.en",
        local_dir=str(destination),
        allow_patterns=["model.bin", "config.json", "tokenizer.json", "vocabulary.*",
                        "preprocessor_config.json"],
    )
    print(destination)
