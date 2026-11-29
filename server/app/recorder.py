"""Optionally keep a copy of streamed audio, to check what a microphone sends.

Off unless APP_SAVE_STREAM_AUDIO is true. Recordings stay on this computer.
"""

import logging
import wave
from collections.abc import AsyncIterator
from datetime import datetime
from pathlib import Path

from .stt.base import CHANNELS, SAMPLE_RATE, SAMPLE_WIDTH

log = logging.getLogger(__name__)


async def save_to_wav(audio: AsyncIterator[bytes], folder: Path) -> AsyncIterator[bytes]:
    """Pass audio through unchanged while writing it to a new WAV file."""
    folder.mkdir(parents=True, exist_ok=True)
    path = folder / f"stream-{datetime.now():%Y%m%d-%H%M%S-%f}.wav"
    with wave.open(str(path), "wb") as writer:
        writer.setnchannels(CHANNELS)
        writer.setsampwidth(SAMPLE_WIDTH)
        writer.setframerate(SAMPLE_RATE)
        try:
            async for chunk in audio:
                writer.writeframesraw(chunk)
                yield chunk
        finally:
            log.info("Saved stream audio to %s", path)
