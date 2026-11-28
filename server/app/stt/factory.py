"""Select a provider from configuration (APP_STT_PROVIDER)."""

from collections.abc import Callable

from ..config import Settings
from .base import STTProvider


def _whisper_local(settings: Settings) -> STTProvider:
    # Imported here so other providers do not need the Whisper libraries.
    from .whisper_local import WhisperLocalProvider

    return WhisperLocalProvider(settings)


PROVIDERS: dict[str, Callable[[Settings], STTProvider]] = {
    "whisper_local": _whisper_local,
}


def create_provider(settings: Settings) -> STTProvider:
    try:
        factory = PROVIDERS[settings.stt_provider]
    except KeyError:
        known = ", ".join(sorted(PROVIDERS))
        raise ValueError(
            f"Unknown STT provider '{settings.stt_provider}'. Known: {known}"
        ) from None
    return factory(settings)
