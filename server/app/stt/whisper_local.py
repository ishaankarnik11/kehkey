"""Whisper running on this computer through faster-whisper."""

import asyncio
import logging
import threading
from pathlib import Path

import numpy as np
from faster_whisper import WhisperModel
from faster_whisper.audio import decode_audio

from ..config import Settings
from .base import SAMPLE_RATE, AudioDecodeError, STTError, Transcript
from .segmented import SegmentedProvider

log = logging.getLogger(__name__)


class WhisperLocalProvider(SegmentedProvider):
    name = "whisper_local"
    label = "Whisper PC"

    def __init__(self, settings: Settings) -> None:
        super().__init__(settings)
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

    def _transcribe_samples(self, pcm: bytes) -> str:
        audio = np.frombuffer(pcm, dtype="<i2").astype(np.float32) / 32768.0
        try:
            return self._run(audio, vad_filter=False)
        except STTError:
            raise
        except Exception as error:
            raise STTError("Whisper failed to transcribe a phrase") from error

    async def transcribe_pcm(self, pcm: bytes) -> str:
        return await asyncio.to_thread(self._transcribe_samples, pcm)
