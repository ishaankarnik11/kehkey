"""Sarvam AI speech-to-text, synchronous REST endpoint.

https://docs.sarvam.ai/api-reference-docs/speech-to-text/transcribe
"""

import io
import wave

import httpx

from ..config import Settings
from .base import CHANNELS, SAMPLE_RATE, SAMPLE_WIDTH
from .cloud import CloudProvider


def _wav(pcm: bytes) -> bytes:
    buffer = io.BytesIO()
    with wave.open(buffer, "wb") as writer:
        writer.setnchannels(CHANNELS)
        writer.setsampwidth(SAMPLE_WIDTH)
        writer.setframerate(SAMPLE_RATE)
        writer.writeframes(pcm)
    return buffer.getvalue()


class SarvamProvider(CloudProvider):
    name = "sarvam"
    label = "Sarvam"
    currency = "INR"
    max_clip_seconds = 29.0  # the endpoint accepts at most 30 s

    @property
    def price_per_hour(self) -> float:
        return self._settings.sarvam_price_per_hour

    def __init__(self, settings: Settings, transport: httpx.AsyncBaseTransport | None = None) -> None:
        super().__init__(
            settings,
            api_key=settings.sarvam_api_key.get_secret_value(),
            key_name="APP_SARVAM_API_KEY",
            base_url=settings.sarvam_base_url,
            auth_header="api-subscription-key",
            transport=transport,
        )

    def info(self) -> dict:
        s = self._settings
        return {"provider": self.name, "model": s.sarvam_model,
                "language": s.sarvam_language, "mode": s.sarvam_mode}

    async def transcribe_pcm(self, pcm: bytes) -> str:
        s = self._settings
        reply = await self._post(
            "/speech-to-text",
            data={"model": s.sarvam_model, "language_code": s.sarvam_language, "mode": s.sarvam_mode},
            files={"file": ("phrase.wav", _wav(pcm), "audio/wav")},
        )
        return self._text(reply, "transcript", "Sarvam")
