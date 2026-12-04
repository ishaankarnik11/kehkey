"""Streaming for providers that transcribe finished clips.

Speech is split at pauses (see segmenter.py) and each phrase is transcribed as
soon as it ends.
"""

import asyncio
from abc import abstractmethod
from collections.abc import AsyncIterator
from pathlib import Path

import numpy as np
from faster_whisper.audio import decode_audio
from pysilero_vad import SileroVoiceActivityDetector

from ..config import Settings
from .base import SAMPLE_RATE, AudioDecodeError, Segment, STTProvider
from .segmenter import AudioSegment, SpeechSegmenter

# Phrases that may wait for transcription before audio intake pauses.
_MAX_QUEUED_PHRASES = 32


class SegmentedProvider(STTProvider):
    def __init__(self, settings: Settings) -> None:
        self._settings = settings

    @abstractmethod
    async def transcribe_pcm(self, pcm: bytes) -> str:
        """Transcribe one clip in the stream's PCM format."""

    def billed_seconds(self, pcm: bytes) -> int:
        """Seconds of audio charged for sending this clip."""
        return 0

    def new_segmenter(self, stretch_ms: int | None = None) -> SpeechSegmenter:
        """Cut at pauses, or with `stretch_ms` only when a stretch is that long."""
        s = self._settings
        # Each stream needs its own detector because it keeps state.
        vad = SileroVoiceActivityDetector()
        return SpeechSegmenter(
            vad.process_chunk,
            threshold=s.vad_threshold,
            min_silence_ms=s.vad_min_silence_ms,
            min_speech_ms=s.vad_min_speech_ms,
            pre_roll_ms=s.vad_pre_roll_ms,
            max_segment_ms=stretch_ms or s.vad_max_segment_ms,
            keep_all=stretch_ms is not None,
        )

    def read_speech(self, path: Path) -> tuple[bytes, int, list[AudioSegment]]:
        """A file as the stream's PCM, its length, and the phrases found in it."""
        try:
            samples = decode_audio(str(path), sampling_rate=SAMPLE_RATE)
        except Exception as error:
            raise AudioDecodeError("Could not decode the audio file") from error
        if samples.size == 0:
            raise AudioDecodeError("The audio file contains no samples")
        pcm = (np.clip(samples, -1.0, 32767 / 32768) * 32768).astype("<i2").tobytes()
        segmenter = self.new_segmenter()
        phrases = segmenter.feed(pcm) + segmenter.flush()
        return pcm, samples.size * 1000 // SAMPLE_RATE, phrases

    async def transcribe_stream(
        self, audio: AsyncIterator[bytes], stretch_ms: int | None = None
    ) -> AsyncIterator[Segment]:
        segmenter = self.new_segmenter(stretch_ms) if stretch_ms else self.new_segmenter()
        queue: asyncio.Queue = asyncio.Queue(maxsize=_MAX_QUEUED_PHRASES)

        async def collect() -> None:
            """Keep reading audio while earlier phrases are transcribed."""
            try:
                async for chunk in audio:
                    for phrase in segmenter.feed(chunk):
                        await queue.put(phrase)
                for phrase in segmenter.flush():
                    await queue.put(phrase)
                await queue.put(None)
            except Exception as error:  # hand it to the consumer
                await queue.put(error)

        collector = asyncio.create_task(collect())
        try:
            while (item := await queue.get()) is not None:
                if isinstance(item, Exception):
                    raise item
                text = await self.transcribe_pcm(item.pcm)
                billed = self.billed_seconds(item.pcm)
                if text or billed:
                    yield Segment(text, item.start_ms, item.end_ms, billed)
        finally:
            collector.cancel()
            await asyncio.gather(collector, return_exceptions=True)
