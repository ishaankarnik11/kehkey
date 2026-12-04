"""The one interface every speech-to-text provider implements."""

from abc import ABC, abstractmethod
from collections.abc import AsyncIterator
from dataclasses import dataclass
from pathlib import Path

# Audio format of the stream operation: signed 16-bit little-endian PCM.
SAMPLE_RATE = 16000
CHANNELS = 1
SAMPLE_WIDTH = 2
STREAM_FORMAT = "pcm_s16le"


class STTError(Exception):
    """The provider could not produce a transcript."""


class AudioDecodeError(STTError):
    """The supplied audio could not be read."""


@dataclass(frozen=True)
class Transcript:
    text: str
    duration_ms: int
    billed_seconds: int = 0  # audio the service charges for


@dataclass(frozen=True)
class Segment:
    """A final transcript of one phrase from a stream.

    The text can be empty: a service may still charge for audio in which it
    heard no words.
    """

    text: str
    start_ms: int
    end_ms: int
    billed_seconds: int = 0


class STTProvider(ABC):
    name: str
    label: str  # shown on the device, at most 12 characters
    currency: str = ""  # of the price, e.g. "INR". Empty means free.

    @property
    def price_per_hour(self) -> float:
        return 0.0

    def cost(self, billed_seconds: int) -> float:
        """Estimated charge, before any taxes."""
        return round(self.price_per_hour * billed_seconds / 3600, 6)

    async def load(self) -> None:
        """Prepare the provider at server start (load models, check keys)."""

    async def close(self) -> None:
        """Release connections at server stop."""

    def info(self) -> dict:
        return {"provider": self.name}

    @abstractmethod
    async def transcribe_file(self, path: Path) -> Transcript:
        """Transcribe a complete audio file (MP3, WAV, ...)."""

    @abstractmethod
    def transcribe_stream(
        self, audio: AsyncIterator[bytes], stretch_ms: int | None = None
    ) -> AsyncIterator[Segment]:
        """Yield final phrase transcripts while audio arrives.

        `audio` yields PCM chunks in the format above, of any size. It ending
        means the speaker released the button: flush what is left.

        Normally text is wanted quickly, so audio is cut at pauses. With
        `stretch_ms` it may wait: cut only when a stretch is that long, which
        transcribes more accurately.
        """
