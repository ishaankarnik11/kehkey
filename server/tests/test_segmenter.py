"""Phrase splitting, with a fake detector: a frame is speech if it is not zeros."""

import pytest

from app.stt.segmenter import FRAME_BYTES, FRAME_MS, SpeechSegmenter

SPEECH = b"\x01" * FRAME_BYTES
SILENCE = bytes(FRAME_BYTES)


def probability(frame: bytes) -> float:
    return 1.0 if any(frame) else 0.0


def make(**kwargs) -> SpeechSegmenter:
    return SpeechSegmenter(probability, **kwargs)


def test_silence_produces_nothing():
    segmenter = make()
    assert segmenter.feed(SILENCE * 100) == []
    assert segmenter.flush() == []


def test_pause_ends_a_phrase():
    segmenter = make()
    found = segmenter.feed(SPEECH * 20 + SILENCE * 30)
    assert len(found) == 1
    assert found[0].pcm.startswith(SPEECH * 20)
    # Only a short tail of the pause is kept.
    assert len(found[0].pcm) < len(SPEECH * 30)
    assert segmenter.flush() == []


def test_two_phrases_have_increasing_timestamps():
    segmenter = make()
    audio = SILENCE * 20 + SPEECH * 20 + SILENCE * 30 + SPEECH * 15 + SILENCE * 30
    first, second = segmenter.feed(audio)
    assert first.start_ms == (20 - 320 // FRAME_MS) * FRAME_MS  # includes pre-roll
    assert second.start_ms >= first.end_ms


def test_short_pause_does_not_split():
    segmenter = make()
    assert segmenter.feed(SPEECH * 20 + SILENCE * 5 + SPEECH * 20) == []
    assert len(segmenter.flush()) == 1


def test_release_flushes_speech_including_partial_frame():
    segmenter = make()
    tail = b"\x01" * 100
    assert segmenter.feed(SPEECH * 10 + tail) == []
    (segment,) = segmenter.flush()
    assert segment.pcm == SPEECH * 10 + tail


def test_click_is_ignored():
    segmenter = make()
    assert segmenter.feed(SPEECH * 2 + SILENCE * 30) == []
    assert segmenter.flush() == []


@pytest.mark.parametrize("chunk", [1, 7, 640, 1024, 4096])
def test_chunk_size_does_not_matter(chunk):
    audio = SILENCE * 5 + SPEECH * 20 + SILENCE * 30 + SPEECH * 10
    whole = make()
    expected = whole.feed(audio) + whole.flush()
    pieces = make()
    got = []
    for offset in range(0, len(audio), chunk):
        got += pieces.feed(audio[offset : offset + chunk])
    got += pieces.flush()
    assert got == expected
    assert len(got) == 2


def test_long_speech_is_split_without_losing_audio():
    segmenter = make(max_segment_ms=2000)
    audio = SPEECH * 200
    found = segmenter.feed(audio) + segmenter.flush()
    assert len(found) > 1
    assert all(len(s.pcm) <= (2000 // FRAME_MS) * FRAME_BYTES for s in found)
    assert b"".join(s.pcm for s in found) == audio


def test_forced_split_prefers_the_quiet_frame():
    probabilities = iter([0.9] * 50 + [0.4] + [0.9] * 20)
    segmenter = SpeechSegmenter(lambda _: next(probabilities), max_segment_ms=62 * FRAME_MS)
    (segment,) = segmenter.feed(SPEECH * 71)
    assert len(segment.pcm) == 51 * FRAME_BYTES


def test_long_stretches_keep_everything_and_ignore_pauses():
    segmenter = make(keep_all=True, max_segment_ms=3000)
    # Speech, a long pause, more speech: one stretch, nothing dropped.
    audio = SILENCE * 5 + SPEECH * 20 + SILENCE * 30 + SPEECH * 10
    assert segmenter.feed(audio) == []
    (segment,) = segmenter.flush()
    assert segment.pcm == audio and segment.start_ms == 0


def test_long_stretches_are_cut_at_a_pause_without_losing_audio():
    limit = 6000 // FRAME_MS
    segmenter = make(keep_all=True, max_segment_ms=6000)
    audio = SPEECH * (limit - 60) + SILENCE * 20 + SPEECH * 150
    found = segmenter.feed(audio) + segmenter.flush()
    assert len(found) == 2
    assert b"".join(segment.pcm for segment in found) == audio
    # The cut falls in the pause, though it is well before the limit.
    assert found[0].pcm.endswith(SILENCE)


def test_long_stretches_of_silence_alone_give_nothing():
    segmenter = make(keep_all=True, max_segment_ms=3000)
    assert segmenter.feed(SILENCE * 300) + segmenter.flush() == []
