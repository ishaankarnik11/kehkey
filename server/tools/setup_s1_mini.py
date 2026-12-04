"""Add "S1-mini" by "Superwhisper" to Ollama, as a refiner model.

    python tools/setup_s1_mini.py                       download (462 MB) and add
    python tools/setup_s1_mini.py --file model.gguf     use a file already downloaded

Needs Ollama running. Licence: Apache 2.0, plus a term that the model keeps the
name above wherever it is used. Read it before shipping the model to others:
https://huggingface.co/superwhisper/s1-mini-GGUF
"""

import argparse
import hashlib
import shutil
import subprocess
import sys
import tempfile
from pathlib import Path

import httpx

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from app.refine.s1mini import OLLAMA_NAME  # noqa: E402

URL = "https://huggingface.co/superwhisper/s1-mini-GGUF/resolve/main/s1-mini-q4_k_m.gguf"
SHA256 = "3b41ebe2502cbd03e811d5d16b022f5ab551eda58d62597d152f89535003c634"

# The server sends the whole prompt itself (see app/refine/s1mini.py), so no
# template is needed here.
MODELFILE = """FROM {model}
PARAMETER temperature 0
PARAMETER num_ctx 4096
"""


def download(target: Path) -> None:
    print(f"Downloading {URL}")
    with httpx.stream("GET", URL, follow_redirects=True, timeout=120) as response:
        response.raise_for_status()
        total, done, shown = int(response.headers.get("content-length", 0)), 0, 0
        with target.open("wb") as file:
            for chunk in response.iter_bytes(1 << 20):
                file.write(chunk)
                done += len(chunk)
                if total and done * 10 // total > shown:
                    shown = done * 10 // total
                    print(f"  {shown * 10}%", flush=True)


def checksum(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as file:
        while chunk := file.read(1 << 20):
            digest.update(chunk)
    return digest.hexdigest()


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--file", type=Path, help="an already downloaded s1-mini-q4_k_m.gguf")
    args = parser.parse_args()
    ollama = shutil.which("ollama")
    if not ollama:
        print("Ollama is not installed or not on PATH.")
        return 1

    with tempfile.TemporaryDirectory() as folder:
        model = args.file.resolve() if args.file else Path(folder) / "s1-mini-q4_k_m.gguf"
        if not args.file:
            download(model)
        if checksum(model) != SHA256:
            print("The file does not match the expected checksum. Not added.")
            return 1
        print("Checksum matches.")
        modelfile = Path(folder) / "Modelfile"
        modelfile.write_text(MODELFILE.format(model=model.as_posix()), encoding="utf-8")
        # Ollama copies the model into its own storage.
        result = subprocess.run([ollama, "create", OLLAMA_NAME, "-f", str(modelfile)])
    if result.returncode:
        return result.returncode
    print(f'Added "S1-mini" by "Superwhisper" to Ollama as {OLLAMA_NAME}.')
    return 0


if __name__ == "__main__":
    sys.exit(main())
