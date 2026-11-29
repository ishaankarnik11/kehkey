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


@dataclass(frozen=True)
class Segment:
    """A final transcript of one phrase from a stream."""

    text: str
    start_ms: int
    end_ms: int


class STTProvider(ABC):
    name: str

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
    def transcribe_stream(self, audio: AsyncIterator[bytes]) -> AsyncIterator[Segment]:
        """Yield final phrase transcripts while audio arrives.

        `audio` yields PCM chunks in the format above, of any size. It ending
        means the speaker released the button: flush what is left.
        """
