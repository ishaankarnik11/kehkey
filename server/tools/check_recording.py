"""Show how a recording would be split into phrases when streamed.

Takes any audio file. Uses the server's own settings and phrase detection.

    python tools/check_recording.py ../firmware/input2.m4a
"""

import argparse
import asyncio
import sys
from pathlib import Path

import numpy as np

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from faster_whisper.audio import decode_audio  # noqa: E402
from pysilero_vad import SileroVoiceActivityDetector  # noqa: E402

from app.config import get_settings  # noqa: E402
from app.stt import create_provider  # noqa: E402
from app.stt.segmenter import FRAME_BYTES, FRAME_MS  # noqa: E402

CHUNK_BYTES = 2048


def pauses(pcm: bytes, threshold: float, at_least_ms: int = 250) -> list:
    """(start_s, length_s) of every gap between speech."""
    vad = SileroVoiceActivityDetector()
    voiced = [
        vad.process_chunk(pcm[i : i + FRAME_BYTES]) >= threshold
        for i in range(0, len(pcm) - FRAME_BYTES + 1, FRAME_BYTES)
    ]
    found, last = [], None
    for index, is_speech in enumerate(voiced):
        if not is_speech:
            continue
        if last is not None and (index - last - 1) * FRAME_MS >= at_least_ms:
            found.append(((last + 1) * FRAME_MS / 1000, (index - last - 1) * FRAME_MS / 1000))
        last = index
    return found


async def run(path: Path) -> None:
    settings = get_settings()
    audio = decode_audio(str(path), sampling_rate=16000)
    pcm = (np.clip(audio, -1, 1) * 32767).astype("<i2").tobytes()
    print(f"{path.name}: {len(audio) / 16000:.2f} s, {len(pcm) + 44} bytes as 16 kHz WAV")
    print(f"A pause of {settings.vad_min_silence_ms} ms ends a phrase.\n")

    print("Pauses of 0.25 s or more:")
    for start, length in pauses(pcm, settings.vad_threshold):
        splits = "ends a phrase" if length * 1000 >= settings.vad_min_silence_ms else "too short"
        print(f"  at {start:6.2f} s  {length:4.2f} s  {splits}")

    provider = create_provider(settings)
    await provider.load()

    async def chunks():
        for offset in range(0, len(pcm), CHUNK_BYTES):
            yield pcm[offset : offset + CHUNK_BYTES]

    print("\nPhrases:")
    async for segment in provider.transcribe_stream(chunks()):
        print(f"  {segment.start_ms / 1000:6.2f} - {segment.end_ms / 1000:6.2f} s  {segment.text}")


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("path", type=Path)
    asyncio.run(run(parser.parse_args().path))


if __name__ == "__main__":
    main()
