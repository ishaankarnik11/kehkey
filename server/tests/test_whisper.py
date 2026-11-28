"""End-to-end with the real model and synthetic speech.

Skipped until tools/make_test_audio.py has been run. Uses APP_WHISPER_MODEL.
"""

import asyncio
import re
import wave
from pathlib import Path

import pytest

from app.config import Settings
from app.stt import AudioDecodeError, create_provider

TESTDATA = Path(__file__).resolve().parent.parent / "testdata"

pytestmark = pytest.mark.skipif(
    not (TESTDATA / "phrases.wav").exists(),
    reason="run tools/make_test_audio.py first",
)


def words(text: str) -> str:
    return " ".join(re.findall(r"[a-z]+", text.lower()))


@pytest.fixture(scope="module")
def provider():
    instance = create_provider(Settings(_env_file=None))
    asyncio.run(instance.load())
    return instance


def read_pcm(name: str) -> bytes:
    with wave.open(str(TESTDATA / name), "rb") as reader:
        return reader.readframes(reader.getnframes())


def stream(provider, pcm: bytes) -> list:
    async def run():
        async def chunks():
            for offset in range(0, len(pcm), 1024):
                yield pcm[offset : offset + 1024]

        return [segment async for segment in provider.transcribe_stream(chunks())]

    return asyncio.run(run())


@pytest.mark.parametrize("name", ["single.wav", "single.mp3"])
def test_file(provider, name):
    result = asyncio.run(provider.transcribe_file(TESTDATA / name))
    assert "test of my voice keyboard" in words(result.text)
    assert result.duration_ms > 1000


def test_stream_splits_at_pauses(provider):
    segments = stream(provider, read_pcm("phrases.wav"))
    assert len(segments) == 3
    assert "voice keyboard" in words(segments[0].text)
    assert "lazy dog" in words(segments[1].text)
    assert "friday morning" in words(segments[2].text)


def test_release_mid_phrase_flushes(provider):
    pcm = read_pcm("single.wav")
    segments = stream(provider, pcm[: int(len(pcm) * 0.6) // 2 * 2])
    assert segments and "test" in words(segments[0].text)


def test_silence_types_nothing(provider, tmp_path):
    assert stream(provider, bytes(16000 * 2 * 3)) == []
    path = tmp_path / "silence.wav"
    with wave.open(str(path), "wb") as writer:
        writer.setnchannels(1)
        writer.setsampwidth(2)
        writer.setframerate(16000)
        writer.writeframes(bytes(16000 * 2 * 3))
    assert asyncio.run(provider.transcribe_file(path)).text == ""


def test_bad_file(provider, tmp_path):
    path = tmp_path / "bad.mp3"
    path.write_bytes(b"this is not audio" * 20)
    with pytest.raises(AudioDecodeError):
        asyncio.run(provider.transcribe_file(path))
