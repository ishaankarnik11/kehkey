"""Cloud providers against a fake service: no key, network or cost."""

import asyncio
import io
import wave

import httpx
import pytest

from app.config import Settings
from app.stt import AudioDecodeError, STTError, create_provider
from app.stt.cloud import CloudProvider
from app.stt.elevenlabs import ElevenLabsProvider
from app.stt.factory import PROVIDERS
from app.stt.segmenter import AudioSegment
from app.stt.sarvam import SarvamProvider

KEY = "secret-key-123"
PCM = b"\x10\x00" * 16000  # one second


def settings(**kwargs) -> Settings:
    return Settings(_env_file=None, sarvam_api_key=KEY, elevenlabs_api_key=KEY, **kwargs)


class Service:
    """Answers each request with the next reply and remembers the requests."""

    def __init__(self, *replies) -> None:
        self.replies = list(replies)
        self.requests = []

    def __call__(self, request: httpx.Request) -> httpx.Response:
        request.read()
        self.requests.append(request)
        reply = self.replies.pop(0)
        if isinstance(reply, Exception):
            raise reply
        return reply


def make(kind, *replies, **kwargs):
    service = Service(*replies)
    provider = kind(settings(**kwargs), transport=httpx.MockTransport(service))
    provider.retry_delay_s = 0
    return provider, service


def test_sarvam_request_and_reply():
    provider, service = make(SarvamProvider, httpx.Response(200, json={"transcript": " Hello there. "}))
    assert asyncio.run(provider.transcribe_pcm(PCM)) == "Hello there."
    (request,) = service.requests
    assert str(request.url) == "https://api.sarvam.ai/speech-to-text"
    assert request.headers["api-subscription-key"] == KEY
    body = request.content
    for expected in (b'name="model"\r\n\r\nsaaras:v4', b'name="language_code"\r\n\r\nen-IN',
                     b'name="mode"\r\n\r\ntranscribe', b'name="file"; filename="phrase.wav"'):
        assert expected in body
    start = body.index(b"RIFF")
    with wave.open(io.BytesIO(body[start : start + 44 + len(PCM)])) as reader:
        assert (reader.getframerate(), reader.getnchannels(), reader.getsampwidth()) == (16000, 1, 2)
        assert reader.readframes(reader.getnframes()) == PCM


def test_elevenlabs_request_and_reply():
    provider, service = make(ElevenLabsProvider, httpx.Response(200, json={"text": "Hi.", "words": []}))
    assert asyncio.run(provider.transcribe_pcm(PCM)) == "Hi."
    (request,) = service.requests
    assert str(request.url) == "https://api.elevenlabs.io/v1/speech-to-text"
    assert request.headers["xi-api-key"] == KEY
    for expected in (b'name="model_id"\r\n\r\nscribe_v3', b'name="file_format"\r\n\r\npcm_s16le_16',
                     b'name="tag_audio_events"\r\n\r\nfalse', b'name="diarize"\r\n\r\nfalse', PCM):
        assert expected in request.content


def test_elevenlabs_skips_clips_too_short_to_send():
    provider, service = make(ElevenLabsProvider)
    assert asyncio.run(provider.transcribe_pcm(PCM[:1000])) == ""
    assert service.requests == []


@pytest.mark.parametrize("kind", [SarvamProvider, ElevenLabsProvider])
@pytest.mark.parametrize("status, words", [(403, "API key"), (402, "out of credits"), (400, "HTTP 400")])
def test_refusals_are_explained_without_retrying(kind, status, words):
    provider, service = make(kind, httpx.Response(status, json={"error": {"message": "nope"}}))
    with pytest.raises(STTError) as caught:
        asyncio.run(provider.transcribe_pcm(PCM))
    assert words in str(caught.value) and "nope" in str(caught.value)
    assert KEY not in str(caught.value)
    assert len(service.requests) == 1


@pytest.mark.parametrize("first", [httpx.Response(429), httpx.Response(503), httpx.ConnectError("down")])
def test_temporary_failure_is_retried_once(first):
    provider, service = make(SarvamProvider, first, httpx.Response(200, json={"transcript": "ok"}))
    assert asyncio.run(provider.transcribe_pcm(PCM)) == "ok"
    assert len(service.requests) == 2


@pytest.mark.parametrize(
    "replies",
    [(httpx.ConnectError("down"), httpx.ConnectTimeout("slow")), (httpx.Response(500), httpx.Response(500))],
)
def test_lasting_failure_becomes_an_stt_error(replies):
    provider, service = make(SarvamProvider, *replies)
    with pytest.raises(STTError):
        asyncio.run(provider.transcribe_pcm(PCM))
    assert len(service.requests) == 2


@pytest.mark.parametrize("reply", [httpx.Response(200, text="<html>"), httpx.Response(200, json={"x": 1})])
def test_unexpected_reply_is_an_stt_error(reply):
    provider, _ = make(SarvamProvider, reply)
    with pytest.raises(STTError):
        asyncio.run(provider.transcribe_pcm(PCM))


@pytest.mark.parametrize("name, variable", [("sarvam", "APP_SARVAM_API_KEY"), ("elevenlabs", "APP_ELEVENLABS_API_KEY")])
def test_missing_key_stops_the_start_with_a_clear_message(name, variable):
    with pytest.raises(ValueError, match=variable):
        create_provider(Settings(_env_file=None, stt_provider=name, sarvam_api_key="", elevenlabs_api_key=""))


def test_every_listed_provider_can_be_created():
    for name in PROVIDERS:
        assert create_provider(settings(stt_provider=name)).name == name


def test_keys_are_hidden_when_settings_are_printed():
    assert KEY not in repr(settings())


class FakePhrases:
    """Stands in for voice detection: reports the given phrases for any audio."""

    def __init__(self, phrases):
        self.phrases = phrases

    def feed(self, pcm):
        return list(self.phrases)

    def flush(self):
        return []


def write_wav(path, seconds):
    with wave.open(str(path), "wb") as writer:
        writer.setnchannels(1)
        writer.setsampwidth(2)
        writer.setframerate(16000)
        writer.writeframes(PCM * seconds)
    return path


@pytest.mark.parametrize("seconds, requests", [(5, 1), (40, 2)])
def test_files_over_the_limit_are_sent_in_phrases(tmp_path, seconds, requests):
    replies = [httpx.Response(200, json={"transcript": f"part {i}"}) for i in range(requests)]
    provider, service = make(SarvamProvider, *replies)
    phrases = [AudioSegment(PCM, 0, 1000), AudioSegment(PCM, 2000, 3000)]
    provider.new_segmenter = lambda: FakePhrases(phrases)
    result = asyncio.run(provider.transcribe_file(write_wav(tmp_path / "a.wav", seconds)))
    assert len(service.requests) == requests
    assert result.text == " ".join(f"part {i}" for i in range(requests))
    assert result.duration_ms == seconds * 1000


def test_silent_file_is_not_sent(tmp_path):
    provider, service = make(ElevenLabsProvider)
    provider.new_segmenter = lambda: FakePhrases([])
    assert asyncio.run(provider.transcribe_file(write_wav(tmp_path / "a.wav", 2))).text == ""
    assert service.requests == []


def test_unreadable_file(tmp_path):
    path = tmp_path / "bad.mp3"
    path.write_bytes(b"not audio" * 30)
    provider, _ = make(SarvamProvider)
    with pytest.raises(AudioDecodeError):
        asyncio.run(provider.transcribe_file(path))


def test_stream_sends_each_phrase_and_drops_empty_text():
    provider, service = make(
        ElevenLabsProvider,
        httpx.Response(200, json={"text": "one"}),
        httpx.Response(200, json={"text": ""}),
    )
    phrases = [AudioSegment(PCM, 0, 1000), AudioSegment(PCM, 2000, 3000)]
    segmenter = FakePhrases([])
    segmenter.flush = lambda: phrases
    provider.new_segmenter = lambda: segmenter

    async def collect():
        async def audio():
            yield PCM

        return [s async for s in provider.transcribe_stream(audio())]

    first, second = asyncio.run(collect())
    assert (first.text, first.start_ms) == ("one", 0)
    # No words, but the service still charges for it.
    assert (second.text, second.billed_seconds) == ("", 1)
    assert len(service.requests) == 2
    assert issubclass(ElevenLabsProvider, CloudProvider)


@pytest.mark.parametrize(
    "kind, currency, per_hour", [(SarvamProvider, "INR", 29.4), (ElevenLabsProvider, "USD", 0.20)]
)
def test_cost_estimate(kind, currency, per_hour):
    provider, _ = make(kind)
    assert provider.currency == currency
    assert provider.billed_seconds(PCM) == 1
    assert provider.billed_seconds(PCM + PCM[:2]) == 2  # rounded up
    assert provider.cost(3600) == pytest.approx(per_hour)


def test_clip_too_short_to_send_costs_nothing():
    provider, _ = make(ElevenLabsProvider)
    assert provider.billed_seconds(PCM[:1000]) == 0


def test_file_cost_covers_every_clip(tmp_path):
    replies = [httpx.Response(200, json={"transcript": "a"})]
    provider, _ = make(SarvamProvider, *replies)
    provider.new_segmenter = lambda: FakePhrases([AudioSegment(PCM, 0, 1000)])
    result = asyncio.run(provider.transcribe_file(write_wav(tmp_path / "a.wav", 5)))
    assert result.billed_seconds == 5
