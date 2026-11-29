"""ElevenLabs Scribe speech-to-text, batch endpoint.

https://elevenlabs.io/docs/api-reference/speech-to-text/convert
"""

import httpx

from ..config import Settings
from .base import SAMPLE_RATE
from .cloud import CloudProvider

# The service rejects clips under 100 ms.
_MIN_BYTES = SAMPLE_RATE // 10 * 2


class ElevenLabsProvider(CloudProvider):
    name = "elevenlabs"
    label = "ElevenLabs"
    currency = "USD"

    @property
    def price_per_hour(self) -> float:
        return self._settings.elevenlabs_price_per_hour

    def billed_seconds(self, pcm: bytes) -> int:
        return super().billed_seconds(pcm) if len(pcm) >= _MIN_BYTES else 0

    def __init__(self, settings: Settings, transport: httpx.AsyncBaseTransport | None = None) -> None:
        super().__init__(
            settings,
            api_key=settings.elevenlabs_api_key.get_secret_value(),
            key_name="APP_ELEVENLABS_API_KEY",
            base_url=settings.elevenlabs_base_url,
            auth_header="xi-api-key",
            transport=transport,
        )

    def info(self) -> dict:
        s = self._settings
        return {"provider": self.name, "model": s.elevenlabs_model, "language": s.elevenlabs_language}

    async def transcribe_pcm(self, pcm: bytes) -> str:
        if len(pcm) < _MIN_BYTES:
            return ""
        s = self._settings
        reply = await self._post(
            "/v1/speech-to-text",
            data={
                "model_id": s.elevenlabs_model,
                "language_code": s.elevenlabs_language,
                # Raw 16 kHz mono PCM, which the service handles fastest.
                "file_format": "pcm_s16le_16",
                # No "(laughter)" style notes and no speaker labels.
                "tag_audio_events": "false",
                "diarize": "false",
            },
            files={"file": ("phrase.pcm", pcm, "application/octet-stream")},
        )
        return self._text(reply, "text", "ElevenLabs")
