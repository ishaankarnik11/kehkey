"""Whisper running on this computer through faster-whisper."""

import asyncio
import logging
import threading
from collections.abc import AsyncIterator
from pathlib import Path

import numpy as np
from faster_whisper import WhisperModel
from faster_whisper.audio import decode_audio
from pysilero_vad import SileroVoiceActivityDetector

from ..config import Settings
from .base import (
    SAMPLE_RATE,
    AudioDecodeError,
    Segment,
    STTError,
    STTProvider,
    Transcript,
)
from .segmenter import AudioSegment, SpeechSegmenter

log = logging.getLogger(__name__)

# Phrases that may wait for transcription before audio intake pauses.
_MAX_QUEUED_PHRASES = 32


class WhisperLocalProvider(STTProvider):
    name = "whisper_local"

    def __init__(self, settings: Settings) -> None:
        self._settings = settings
        self._model: WhisperModel | None = None
        # One inference at a time. A thread lock (not an asyncio lock) stays
        # held while the worker thread runs, even if the request is cancelled.
        self._lock = threading.Lock()

    def info(self) -> dict:
        s = self._settings
        return {
            "provider": self.name,
            "model": s.whisper_model,
            "device": s.whisper_device,
            "compute_type": s.whisper_compute_type,
        }

    async def load(self) -> None:
        await asyncio.to_thread(self._load_model)

    def _load_model(self) -> None:
        s = self._settings
        options = dict(
            device=s.whisper_device,
            compute_type=s.whisper_compute_type,
            cpu_threads=s.whisper_cpu_threads,
        )
        log.info("Loading Whisper model %s (%s)", s.whisper_model, options)
        try:
            # Use the cached copy first, so the server starts without internet.
            self._model = WhisperModel(s.whisper_model, local_files_only=True, **options)
        except Exception:  # not downloaded yet
            log.info("Model is not cached. Downloading it once.")
            self._model = WhisperModel(s.whisper_model, **options)

        # The first inference is slow, so do it now instead of on first use.
        self._run(np.zeros(SAMPLE_RATE, dtype=np.float32), vad_filter=False)
        log.info("Whisper model ready")

    def _run(self, audio: np.ndarray, *, vad_filter: bool) -> str:
        if self._model is None:
            raise STTError("Whisper model is not loaded")
        with self._lock:
            segments, _ = self._model.transcribe(
                audio,
                language="en",
                beam_size=self._settings.whisper_beam_size,
                vad_filter=vad_filter,
                condition_on_previous_text=False,
                without_timestamps=True,
            )
            # `segments` is lazy: the work happens while it is consumed.
            return " ".join(part.text.strip() for part in segments).strip()

    def _transcribe_path(self, path: Path) -> Transcript:
        try:
            audio = decode_audio(str(path), sampling_rate=SAMPLE_RATE)
        except Exception as error:
            raise AudioDecodeError("Could not decode the audio file") from error
        if audio.size == 0:
            raise AudioDecodeError("The audio file contains no samples")
        try:
            text = self._run(audio, vad_filter=True)
        except STTError:
            raise
        except Exception as error:
            raise STTError("Whisper failed to transcribe the file") from error
        return Transcript(text=text, duration_ms=audio.size * 1000 // SAMPLE_RATE)

    async def transcribe_file(self, path: Path) -> Transcript:
        return await asyncio.to_thread(self._transcribe_path, path)

    def _transcribe_phrase(self, phrase: AudioSegment) -> Segment:
        audio = np.frombuffer(phrase.pcm, dtype="<i2").astype(np.float32) / 32768.0
        try:
            text = self._run(audio, vad_filter=False)
        except STTError:
            raise
        except Exception as error:
            raise STTError("Whisper failed to transcribe a phrase") from error
        return Segment(text=text, start_ms=phrase.start_ms, end_ms=phrase.end_ms)

    def _new_segmenter(self) -> SpeechSegmenter:
        s = self._settings
        # Each stream needs its own detector because it keeps state.
        vad = SileroVoiceActivityDetector()
        return SpeechSegmenter(
            vad.process_chunk,
            threshold=s.vad_threshold,
            min_silence_ms=s.vad_min_silence_ms,
            min_speech_ms=s.vad_min_speech_ms,
            pre_roll_ms=s.vad_pre_roll_ms,
            max_segment_ms=s.vad_max_segment_ms,
        )

    async def transcribe_stream(self, audio: AsyncIterator[bytes]) -> AsyncIterator[Segment]:
        segmenter = self._new_segmenter()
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
                segment = await asyncio.to_thread(self._transcribe_phrase, item)
                if segment.text:
                    yield segment
        finally:
            collector.cancel()
            await asyncio.gather(collector, return_exceptions=True)
