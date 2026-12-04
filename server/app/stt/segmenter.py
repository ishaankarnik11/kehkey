"""Split a live PCM stream into phrases at pauses, using voice activity detection."""

from collections import deque
from collections.abc import Callable
from dataclasses import dataclass

from .base import SAMPLE_RATE, SAMPLE_WIDTH

# Silero VAD works on fixed frames of 512 samples (32 ms at 16 kHz).
FRAME_SAMPLES = 512
FRAME_BYTES = FRAME_SAMPLES * SAMPLE_WIDTH
FRAME_MS = FRAME_SAMPLES * 1000 // SAMPLE_RATE

# Silence kept after the last speech frame, so word endings are not clipped.
TAIL_PADDING_MS = 224
# How far back to look for a quiet spot when a phrase hits the length limit.
SPLIT_SEARCH_MS = 3000
# The same for long stretches: a wider look finds a clearer pause.
LONG_SPLIT_SEARCH_MS = 8000


@dataclass(frozen=True)
class AudioSegment:
    pcm: bytes
    start_ms: int
    end_ms: int


@dataclass
class _Frame:
    index: int
    pcm: bytes
    probability: float


class SpeechSegmenter:
    """Feed PCM in any chunk size and get finished phrases back.

    `speech_probability` takes exactly FRAME_BYTES of audio and returns 0..1.
    Memory use is bounded by the maximum phrase length.

    With `keep_all` nothing is cut at pauses: all the audio is kept and cut only
    at the length limit, at its quietest recent moment. A transcriber given long
    stretches with their surroundings makes far fewer mistakes.
    """

    def __init__(
        self,
        speech_probability: Callable[[bytes], float],
        *,
        threshold: float = 0.5,
        min_silence_ms: int = 600,
        min_speech_ms: int = 160,
        pre_roll_ms: int = 320,
        max_segment_ms: int = 15000,
        keep_all: bool = False,
    ) -> None:
        self._probability = speech_probability
        self._start_threshold = threshold
        self._end_threshold = max(threshold - 0.15, 0.01)
        self._min_silence = max(1, min_silence_ms // FRAME_MS)
        self._min_speech = max(1, min_speech_ms // FRAME_MS)
        self._max_frames = max(2, max_segment_ms // FRAME_MS)
        self._keep_all = keep_all
        search = LONG_SPLIT_SEARCH_MS if keep_all else SPLIT_SEARCH_MS
        self._split_search = search // FRAME_MS
        self._tail = TAIL_PADDING_MS // FRAME_MS
        self._pre_roll: deque[_Frame] = deque(maxlen=pre_roll_ms // FRAME_MS)
        self._pending = bytearray()
        self._frames: list[_Frame] = []  # the phrase being collected
        self._silence = 0
        self._next_index = 0

    def feed(self, pcm: bytes) -> list[AudioSegment]:
        self._pending.extend(pcm)
        finished: list[AudioSegment] = []
        offset = 0
        while len(self._pending) - offset >= FRAME_BYTES:
            chunk = bytes(self._pending[offset : offset + FRAME_BYTES])
            offset += FRAME_BYTES
            frame = _Frame(self._next_index, chunk, self._probability(chunk))
            self._next_index += 1
            segment = self._add(frame)
            if segment:
                finished.append(segment)
        del self._pending[:offset]
        return finished

    def flush(self) -> list[AudioSegment]:
        """End of stream: return the phrase still in progress, if any."""
        remainder = bytes(self._pending[: len(self._pending) // SAMPLE_WIDTH * SAMPLE_WIDTH])
        self._pending.clear()
        frames, self._frames = self._frames, []
        self._silence = 0
        self._pre_roll.clear()
        segment = self._build(frames, remainder)
        return [segment] if segment else []

    def _add(self, frame: _Frame) -> AudioSegment | None:
        is_speech = frame.probability >= self._start_threshold

        if self._keep_all:
            self._frames.append(frame)
            return self._force_split() if len(self._frames) >= self._max_frames else None

        if not self._frames:
            if is_speech:
                self._frames = [*self._pre_roll, frame]
                self._pre_roll.clear()
                self._silence = 0
            else:
                self._pre_roll.append(frame)
            return None

        self._frames.append(frame)
        if is_speech:
            self._silence = 0
        elif frame.probability < self._end_threshold or self._silence:
            self._silence += 1

        if self._silence >= self._min_silence:
            keep = len(self._frames) - max(self._silence - self._tail, 0)
            phrase, rest = self._frames[:keep], self._frames[keep:]
            self._frames = []
            self._silence = 0
            self._pre_roll.extend(rest)
            return self._build(phrase)

        if len(self._frames) >= self._max_frames:
            return self._force_split()
        return None

    def _force_split(self) -> AudioSegment | None:
        """Cut a long phrase at its quietest recent frame."""
        length = len(self._frames)
        first = max(1, length - self._split_search, length // 2)
        # Search newest first so ties keep the phrase as long as possible.
        cut = min(
            range(length - 1, first - 1, -1),
            key=lambda i: self._frames[i].probability,
        )
        phrase, self._frames = self._frames[: cut + 1], self._frames[cut + 1 :]
        self._silence = 0
        return self._build(phrase)

    def _build(self, frames: list[_Frame], remainder: bytes = b"") -> AudioSegment | None:
        if not frames:
            return None
        voiced = sum(f.probability >= self._start_threshold for f in frames)
        if voiced < self._min_speech:
            return None
        pcm = b"".join(f.pcm for f in frames) + remainder
        start_ms = frames[0].index * FRAME_MS
        duration_ms = len(pcm) // SAMPLE_WIDTH * 1000 // SAMPLE_RATE
        return AudioSegment(pcm, start_ms, start_ms + duration_ms)
