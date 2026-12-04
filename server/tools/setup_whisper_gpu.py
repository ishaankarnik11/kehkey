"""Install Whisper for the graphics card: whisper.cpp and the large-v3 model.

    python tools/setup_whisper_gpu.py

Windows with a Vulkan graphics card (AMD, Intel or NVIDIA). Downloads about
3.1 GB into the engines/ folder, which git ignores. The program is the Vulkan
build published by the Lemonade project (whisper.cpp itself has none for
Windows); the model is from the whisper.cpp authors. Both are used only if
their checksums match the ones recorded here.
"""

import hashlib
import platform
import sys
import time
import zipfile
from pathlib import Path

import httpx

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from app.config import Settings  # noqa: E402

PROGRAM = (
    "https://github.com/lemonade-sdk/whisper.cpp-rocm/releases/download/v1.8.4/"
    "whisper-v1.8.4-windows-vulkan-x64.zip",
    "e0d20a0f92e31b98adc0faf71172efc810b701e6391a9d858ca045bff26f77cd",
)
MODEL = (
    "https://huggingface.co/ggerganov/whisper.cpp/resolve/main/ggml-large-v3.bin",
    "64d182b440b98d5203c4f9bd541544d84c605196c4f7b845dfa11fb23594d1e2",
)


def checksum(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as file:
        while chunk := file.read(1 << 22):
            digest.update(chunk)
    return digest.hexdigest()


def fetch(url: str, target: Path) -> None:
    """Download, carrying on from where an interrupted download stopped."""
    part = target.with_name(target.name + ".part")
    print(f"Downloading {target.name}", flush=True)
    for _ in range(8):
        done = part.stat().st_size if part.exists() else 0
        headers = {"Range": f"bytes={done}-"} if done else {}
        try:
            with httpx.stream("GET", url, headers=headers, follow_redirects=True, timeout=60) as reply:
                if reply.status_code != 416:  # 416: nothing left to fetch
                    reply.raise_for_status()
                    with part.open("ab" if done and reply.status_code == 206 else "wb") as file:
                        for chunk in reply.iter_bytes(1 << 20):
                            file.write(chunk)
            part.replace(target)
            return
        except httpx.TransportError as error:
            print(f"  interrupted ({type(error).__name__}), trying again", flush=True)
            time.sleep(5)
    raise SystemExit(f"Could not download {target.name}. Run this again to continue.")


def verified(source: tuple[str, str], target: Path) -> Path:
    url, expected = source
    if not target.exists():
        target.parent.mkdir(parents=True, exist_ok=True)
        fetch(url, target)
    if checksum(target) != expected:
        raise SystemExit(f"{target} does not match its expected checksum. Delete it and run again.")
    print(f"{target.name}: checksum matches")
    return target


def main() -> int:
    if platform.system() != "Windows":
        print("This installs a Windows program. It is not needed or tested elsewhere.")
        return 1
    settings = Settings()
    program, model = settings.whisper_gpu_program, settings.whisper_gpu_model
    verified(MODEL, model)
    if not program.is_file():
        archive_path = verified(PROGRAM, program.parent.parent / PROGRAM[0].rsplit("/", 1)[1])
        with zipfile.ZipFile(archive_path) as archive:
            if any(n.startswith(("/", "\\")) or ".." in n or ":" in n for n in archive.namelist()):
                raise SystemExit("The archive has unsafe file names. Not unpacked.")
            archive.extractall(program.parent)
    if not program.is_file():
        raise SystemExit(f"{program} is not in the archive.")
    print("Ready. Restart the server; the service appears as 'Whisper GPU'.")
    return 0


if __name__ == "__main__":
    sys.exit(main())
