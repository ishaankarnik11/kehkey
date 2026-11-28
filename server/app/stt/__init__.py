"""Speech-to-text providers."""

from .base import AudioDecodeError, Segment, STTError, STTProvider, Transcript
from .factory import create_provider

__all__ = [
    "AudioDecodeError",
    "Segment",
    "STTError",
    "STTProvider",
    "Transcript",
    "create_provider",
]
