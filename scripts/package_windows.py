"""Build the separate application and vision payloads for the Windows installer."""
import importlib.metadata
import sys
from pathlib import Path
from zipfile import ZIP_DEFLATED, ZipFile


def package(directory: Path):
    bundle = directory / "Jarvis"
    notices = directory / "notices"
    for name in ("Apache-2.0.txt", "llama.cpp.txt", "whisper.txt", "CTranslate2.txt"):
        if not (notices / name).is_file():
            raise FileNotFoundError(notices / name)
    vision = bundle / "models/qwen3-vl-2b"
    if not (bundle / "Jarvis.exe").is_file() or len(list(vision.glob("*.gguf"))) != 2:
        raise ValueError("Run Build-Jarvis.ps1 -IncludeModels first")
    with ZipFile(directory / "Jarvis-App.zip", "w", ZIP_DEFLATED, compresslevel=2) as app:
        for path in bundle.rglob("*"):
            relative = path.relative_to(bundle)
            if relative.parts[0] not in {"Jarvis.exe", "_internal", "models", ".runtime",
                                         "OPENAGENT-LICENSE.txt", "README.md"}:
                continue
            if path.is_file() and not path.is_relative_to(vision) and not {".cache", ".jarvis"} & set(relative.parts):
                app.write(path, relative)
        for notice in notices.glob("*.txt"):
            app.write(notice, "licenses/" + notice.name)
        for dist in importlib.metadata.distributions():
            for file in dist.files or ():
                if ".dist-info/" in str(file) and file.name.lower().startswith(("license", "copying", "notice")):
                    source = Path(dist.locate_file(file))
                    if source.is_file() and ".." not in file.parts:
                        app.write(source, "licenses/" + str(file))
        app.write(Path(sys.base_prefix) / "LICENSE.txt", "licenses/Python.txt")


def package_vision(directory: Path):
    bundle = directory / "Jarvis"
    vision = bundle / "models/qwen3-vl-2b"
    with ZipFile(directory / "Jarvis-Vision.zip", "w") as models:
        for path in vision.glob("*.gguf"):
            models.write(path, path.relative_to(bundle))
        models.write(directory / "notices/Apache-2.0.txt", "licenses/Qwen-Apache-2.0.txt")


if __name__ == "__main__":
    package(Path(sys.argv[1]))
    package_vision(Path(sys.argv[1]))
