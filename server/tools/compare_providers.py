"""Transcribe the same recordings with each speech-to-text provider.

Each file is streamed the way the device sends it, phrase by phrase. Services
without an API key in .env are skipped. Running this SENDS THE RECORDINGS to
every cloud service that has a key, and may use credits.

    python tools/compare_providers.py ../firmware/input.m4a testdata/streams/FILE.wav
"""

import argparse
import asyncio
import sys
import time
from pathlib import Path

import numpy as np

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from faster_whisper.audio import decode_audio  # noqa: E402

from app.config import get_settings  # noqa: E402
from app.stt import STTError, create_provider  # noqa: E402
from app.stt.factory import PROVIDERS  # noqa: E402
from app.textclean import clean_for_typing  # noqa: E402

CHUNK_BYTES = 2048


async def stream(provider, pcm: bytes) -> list[str]:
    async def chunks():
        for offset in range(0, len(pcm), CHUNK_BYTES):
            yield pcm[offset : offset + CHUNK_BYTES]

    return [segment.text async for segment in provider.transcribe_stream(chunks())]


async def run(paths: list[Path], names: list[str]) -> None:
    providers = {}
    for name in names:
        settings = get_settings().model_copy(update={"stt_provider": name})
        try:
            providers[name] = create_provider(settings)
        except ValueError as error:
            print(f"Skipping {name}: {error}")
            continue
        await providers[name].load()

    try:
        for path in paths:
            samples = decode_audio(str(path), sampling_rate=16000)
            pcm = (np.clip(samples, -1.0, 32767 / 32768) * 32768).astype("<i2").tobytes()
            print(f"\n{path.name}  ({len(samples) / 16000:.1f} s)")
            for name, provider in providers.items():
                for label, work in (("phrases", None), ("whole", path)):
                    started = time.perf_counter()
                    try:
                        if work is None:
                            parts = await stream(provider, pcm)
                            text = " | ".join(clean_for_typing(p) for p in parts)
                        else:
                            text = clean_for_typing((await provider.transcribe_file(work)).text)
                    except STTError as error:
                        text = f"ERROR: {error}"
                    print(f"  {name:14} {label:7} {time.perf_counter() - started:5.1f} s  {text}")
    finally:
        for provider in providers.values():
            await provider.close()


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("files", nargs="+", type=Path)
    parser.add_argument("--providers", nargs="+", choices=sorted(PROVIDERS), default=sorted(PROVIDERS))
    args = parser.parse_args()
    missing = [str(f) for f in args.files if not f.is_file()]
    if missing:
        parser.error("no such file: " + ", ".join(missing))
    sys.stdout.reconfigure(errors="replace")
    asyncio.run(run(args.files, args.providers))


if __name__ == "__main__":
    main()
