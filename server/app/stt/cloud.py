"""What cloud speech-to-text services have in common.

The speech leaves this computer: each phrase is sent to the service. API keys
come from server/.env and are never sent to the device or written to logs.
"""

import asyncio
import logging
import math
from pathlib import Path

import httpx
import numpy as np
from faster_whisper.audio import decode_audio

from ..config import Settings
from .base import SAMPLE_RATE, SAMPLE_WIDTH, AudioDecodeError, STTError, Transcript
from .segmented import SegmentedProvider

log = logging.getLogger(__name__)

_RETRY_STATUSES = {429, 500, 502, 503, 504}
_ATTEMPTS = 2
_HINTS = {401: "check the API key", 403: "check the API key", 402: "out of credits",
          429: "rate limit reached"}


class CloudProvider(SegmentedProvider):
    """Subclasses describe one service's request and response."""

    # Longest clip the service accepts in one request. None means no limit
    # that matters here.
    max_clip_seconds: float | None = None
    retry_delay_s = 0.5

    def __init__(
        self,
        settings: Settings,
        *,
        api_key: str,
        key_name: str,
        base_url: str,
        auth_header: str,
        transport: httpx.AsyncBaseTransport | None = None,
    ) -> None:
        super().__init__(settings)
        if not api_key:
            raise ValueError(f"{key_name} is not set. Add it to server/.env")
        self._client = httpx.AsyncClient(
            base_url=base_url,
            headers={auth_header: api_key},
            timeout=settings.api_timeout_s,
            transport=transport,
        )

    async def close(self) -> None:
        await self._client.aclose()

    def billed_seconds(self, pcm: bytes) -> int:
        # Both services bill by the second. Rounding each clip up keeps the
        # estimate from being too low.
        return math.ceil(len(pcm) / (SAMPLE_RATE * SAMPLE_WIDTH))

    async def _post(self, path: str, data: dict, files: dict) -> dict:
        for attempt in range(1, _ATTEMPTS + 1):
            retry = attempt < _ATTEMPTS
            try:
                response = await self._client.post(path, data=data, files=files)
            except httpx.TransportError as error:
                if not retry:
                    raise STTError(
                        f"Cannot reach {self.name} ({type(error).__name__}). Check the internet connection"
                    ) from error
            else:
                if response.is_success:
                    try:
                        return response.json()
                    except ValueError as error:
                        raise STTError(f"{self.name} sent an unreadable reply") from error
                if not (retry and response.status_code in _RETRY_STATUSES):
                    hint = _HINTS.get(response.status_code)
                    detail = " ".join(response.text.split())[:200]
                    raise STTError(
                        f"{self.name} returned HTTP {response.status_code}"
                        f"{f' ({hint})' if hint else ''}: {detail}"
                    )
            log.warning("%s request failed, trying again", self.name)
            await asyncio.sleep(self.retry_delay_s)
        raise AssertionError("unreachable")

    @staticmethod
    def _text(reply: dict, field: str, service: str) -> str:
        text = reply.get(field) if isinstance(reply, dict) else None
        if not isinstance(text, str):
            raise STTError(f"{service} reply has no '{field}' field")
        return text.strip()

    def _prepare(self, path: Path) -> tuple[list[bytes], int]:
        """Decode a file into the clips to send, skipping files without speech."""
        try:
            samples = decode_audio(str(path), sampling_rate=SAMPLE_RATE)
        except Exception as error:
            raise AudioDecodeError("Could not decode the audio file") from error
        if samples.size == 0:
            raise AudioDecodeError("The audio file contains no samples")
        pcm = (np.clip(samples, -1.0, 32767 / 32768) * 32768).astype("<i2").tobytes()
        duration_ms = samples.size * 1000 // SAMPLE_RATE

        segmenter = self.new_segmenter()
        phrases = segmenter.feed(pcm) + segmenter.flush()
        if not phrases:
            return [], duration_ms  # silence costs nothing and invites invented words
        limit = self.max_clip_seconds
        if limit is None or len(pcm) <= limit * SAMPLE_RATE * SAMPLE_WIDTH:
            return [pcm], duration_ms
        return [phrase.pcm for phrase in phrases], duration_ms

    async def transcribe_file(self, path: Path) -> Transcript:
        clips, duration_ms = await asyncio.to_thread(self._prepare, path)
        texts = [await self.transcribe_pcm(clip) for clip in clips]
        return Transcript(
            text=" ".join(t for t in texts if t),
            duration_ms=duration_ms,
            billed_seconds=sum(self.billed_seconds(clip) for clip in clips),
        )
