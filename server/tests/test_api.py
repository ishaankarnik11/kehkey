"""API contract tests with a fake provider (no model needed)."""

import wave
from pathlib import Path

import pytest
from fastapi.testclient import TestClient
from starlette.websockets import WebSocketDisconnect

from app.config import Settings
from app.main import create_app
from app.stt import AudioDecodeError, Segment, STTError, STTProvider, Transcript
from app.stt.choices import create_providers
from app.textclean import clean_for_typing, split_for_typing

TOKEN = "test-token"
AUTH = {"Authorization": f"Bearer {TOKEN}"}
STREAM = "/api/v1/transcribe/stream"


class FakeProvider(STTProvider):
    name = "fake"
    label = "Fake"

    async def transcribe_file(self, path: Path) -> Transcript:
        data = path.read_bytes()
        if data == b"garbage":
            raise AudioDecodeError("Could not decode the audio file")
        if data == b"crash":
            raise STTError("boom")
        return Transcript(text=f" It’s {len(data)} bytes…\n", duration_ms=1)

    async def transcribe_stream(self, audio, stretch_ms=None):
        self.stretch_ms = stretch_ms
        total = 0
        async for chunk in audio:
            if chunk == b"crash":
                raise STTError("boom")
            total += len(chunk)
        yield Segment(text="\U0001f600", start_ms=0, end_ms=1)  # nothing typeable
        yield Segment(text=f"got {total}", start_ms=0, end_ms=2)


def settings(**kwargs) -> Settings:
    # No step log unless a test asks: it would be written into the real folder.
    kwargs = {"refine_trace": False, **kwargs}
    return Settings(_env_file=None, token=TOKEN, machine_name="Test box", **kwargs)


@pytest.fixture
def client():
    with TestClient(create_app(settings(), FakeProvider())) as test_client:
        yield test_client


@pytest.mark.parametrize("token", ["", "change-me"])
def test_server_refuses_to_start_without_a_real_token(token):
    with pytest.raises(RuntimeError):
        create_app(Settings(_env_file=None, token=token), FakeProvider())


def test_health_needs_no_token_and_reveals_little(client):
    assert client.get("/api/v1/health").json() == {"status": "ok", "api": "v1"}


def test_info_names_the_machine(client):
    assert client.get("/api/v1/info", headers=AUTH).json()["machine"] == "Test box"


@pytest.mark.parametrize("headers", [{}, {"Authorization": "Bearer nope"}, {"Authorization": TOKEN}])
def test_bad_token_is_rejected(client, headers):
    for response in (
        client.get("/api/v1/info", headers=headers),
        client.post("/api/v1/transcribe", content=b"abc", headers=headers),
    ):
        assert response.status_code == 401
        assert response.json()["error"]["code"] == "unauthorized"
    with pytest.raises(WebSocketDisconnect) as rejected:
        with client.websocket_connect(STREAM, headers=headers):
            pass
    assert rejected.value.code == 1008


def test_file_returns_typeable_text(client):
    body = client.post("/api/v1/transcribe", content=b"abcd", headers=AUTH).json()
    assert body["text"] == "It's 4 bytes..."
    assert body["machine"] == "Test box"


@pytest.mark.parametrize(
    "content, status, code",
    [(b"", 400, "empty_audio"), (b"garbage", 400, "bad_audio"), (b"crash", 502, "stt_failed")],
)
def test_file_errors(client, content, status, code):
    response = client.post("/api/v1/transcribe", content=content, headers=AUTH)
    assert response.status_code == status
    assert response.json()["error"]["code"] == code


def test_multipart_is_refused_clearly(client):
    response = client.post("/api/v1/transcribe", files={"file": b"abc"}, headers=AUTH)
    assert response.status_code == 415


def test_upload_limit():
    with TestClient(create_app(settings(max_upload_bytes=3), FakeProvider())) as client:
        response = client.post("/api/v1/transcribe", content=b"abcd", headers=AUTH)
    assert response.status_code == 413


def test_stream_protocol(client):
    with client.websocket_connect(STREAM, headers=AUTH) as socket:
        assert socket.receive_json()["type"] == "ready"
        socket.send_json({"type": "start", "sample_rate": 16000})
        socket.send_bytes(bytes(10))
        socket.send_bytes(bytes(6))
        socket.send_json({"type": "stop"})
        transcript = socket.receive_json()
        assert transcript == {
            "type": "transcript", "final": True, "seq": 0,
            "text": "got 16", "start_ms": 0, "end_ms": 2,
        }
        assert socket.receive_json() == {"type": "done", "segments": 1}


@pytest.mark.parametrize(
    "send, code",
    [
        (lambda s: s.send_json({"type": "start", "sample_rate": 8000}), "unsupported_format"),
        (lambda s: s.send_text("not json"), "bad_message"),
        (lambda s: s.send_json({"type": "dance"}), "bad_message"),
        (lambda s: s.send_bytes(b"crash"), "stt_failed"),
    ],
)
def test_stream_errors(client, send, code):
    with client.websocket_connect(STREAM, headers=AUTH) as socket:
        socket.receive_json()
        send(socket)
        message = socket.receive_json()
    assert (message["type"], message["code"]) == ("error", code)


class PaidProvider(FakeProvider):
    label = "Paid"
    currency = "INR"
    price_per_hour = 36.0  # one paisa per second

    async def transcribe_file(self, path: Path) -> Transcript:
        return Transcript(text="words", duration_ms=2500, billed_seconds=3)

    async def transcribe_stream(self, audio, stretch_ms=None):
        async for _ in audio:
            pass
        yield Segment(text="", start_ms=0, end_ms=1, billed_seconds=2)  # charged, no words
        yield Segment(text="hello", start_ms=2, end_ms=3, billed_seconds=5)


def test_service_and_cost_are_reported():
    with TestClient(create_app(settings(), PaidProvider())) as client:
        stt = client.get("/api/v1/info", headers=AUTH).json()["stt"]
        assert (stt["label"], stt["currency"]) == ("Paid", "INR")
        cost = client.post("/api/v1/transcribe", content=b"abc", headers=AUTH).json()["cost"]
        assert cost == {"billed_seconds": 3, "amount": 0.03, "currency": "INR"}
        with client.websocket_connect(STREAM, headers=AUTH) as socket:
            ready = socket.receive_json()
            assert (ready["service"], ready["currency"]) == ("Paid", "INR")
            socket.send_json({"type": "stop"})
            messages = [socket.receive_json() for _ in range(4)]
    assert [m["type"] for m in messages] == ["usage", "usage", "transcript", "done"]
    assert [m["amount"] for m in messages[:2]] == [0.02, 0.05]
    assert messages[3]["segments"] == 1


def test_free_service_reports_no_usage(client):
    cost = client.post("/api/v1/transcribe", content=b"abcd", headers=AUTH).json()["cost"]
    assert cost == {"billed_seconds": 0, "amount": 0.0, "currency": ""}


class OtherProvider(FakeProvider):
    name = "other"
    label = "Other"

    async def transcribe_file(self, path: Path) -> Transcript:
        return Transcript(text="from the other one", duration_ms=1)


class BrokenProvider(FakeProvider):
    name = "broken"

    async def load(self) -> None:
        raise RuntimeError("no model")


def test_device_chooses_the_service():
    app = create_app(settings(), FakeProvider(), others=[OtherProvider(), BrokenProvider()])
    with TestClient(app) as client:
        stt = client.get("/api/v1/info", headers=AUTH).json()["stt"]
        assert stt["provider"] == "fake"
        # The one that failed to load is not offered.
        assert [c["id"] for c in stt["choices"]] == ["fake", "other"]
        assert stt["choices"][1] == {"id": "other", "label": "Other", "currency": ""}

        def post(query):
            return client.post("/api/v1/transcribe" + query, content=b"abc", headers=AUTH)

        assert post("?provider=other").json()["text"] == "from the other one"
        assert post("?provider=").json()["text"] != "from the other one"
        refused = post("?provider=broken")
        assert (refused.status_code, refused.json()["error"]["code"]) == (400, "unknown_provider")

        for query, name in (("", "fake"), ("?provider=other", "other")):
            with client.websocket_connect(STREAM + query, headers=AUTH) as socket:
                assert socket.receive_json()["provider"] == name
        with client.websocket_connect(STREAM + "?provider=nope", headers=AUTH) as socket:
            assert socket.receive_json()["code"] == "unknown_provider"


def test_configured_choices_leave_out_services_without_a_key():
    def offered(**kwargs):
        providers = create_providers(settings(**kwargs))
        return providers.default.name, [p.name for p in providers.offered()]

    both = "sarvam,whisper_local"
    assert offered(stt_choices=both, sarvam_api_key="") == ("whisper_local", ["whisper_local"])
    assert offered(stt_choices=both, sarvam_api_key="k") == (
        "whisper_local", ["sarvam", "whisper_local"])
    # The default is offered even if the list omits it.
    assert offered(stt_provider="sarvam", stt_choices="whisper_local", sarvam_api_key="k") == (
        "sarvam", ["whisper_local", "sarvam"])
    with pytest.raises(ValueError, match="nonsense"):
        create_providers(settings(stt_choices="nonsense"))


class TalkativeProvider(FakeProvider):
    """Two phrases while audio arrives; fails at the end if asked to."""

    async def transcribe_stream(self, audio, stretch_ms=None):
        self.stretch_ms = stretch_ms
        yield Segment(text="one two three", start_ms=0, end_ms=10)
        yield Segment(text="four five", start_ms=20, end_ms=30)
        async for chunk in audio:
            if chunk == b"crash":
                raise STTError("boom")


def dictate(query, send=None, **kwargs):
    with TestClient(create_app(settings(**kwargs), TalkativeProvider())) as client:
        with client.websocket_connect(STREAM + query, headers=AUTH) as socket:
            messages = [socket.receive_json()]
            if send:
                socket.send_bytes(send)
            socket.send_json({"type": "stop"})
            while messages[-1]["type"] not in ("done", "error"):
                messages.append(socket.receive_json())
    return messages


def test_dictation_sends_one_block_at_the_end():
    ready, text, done = dictate("?mode=dictation")
    assert ready["mode"] == "dictation"
    assert (text["text"], text["start_ms"], text["end_ms"]) == ("one two three four five", 0, 30)
    assert done == {"type": "done", "segments": 1}


def test_live_mode_still_sends_each_phrase():
    for query in ("", "?mode=live"):
        messages = dictate(query)
        assert messages[0]["mode"] == "live"
        assert [m.get("text") for m in messages[1:-1]] == ["one two three", "four five"]


def test_long_dictation_arrives_in_pieces():
    messages = dictate("?mode=dictation", dictation_piece_chars=20)
    pieces = [m["text"] for m in messages if m["type"] == "transcript"]
    assert pieces == ["one two three four", "five"]
    assert [m["seq"] for m in messages if m["type"] == "transcript"] == [0, 1]


def test_dictation_keeps_the_text_when_something_fails():
    ready, text, error = dictate("?mode=dictation", send=b"crash")
    assert text["text"] == "one two three four five"
    assert error["code"] == "stt_failed"


def test_unknown_mode_is_refused():
    with TestClient(create_app(settings(), FakeProvider())) as client:
        with client.websocket_connect(STREAM + "?mode=poetry", headers=AUTH) as socket:
            assert socket.receive_json()["code"] == "unknown_mode"


@pytest.mark.parametrize(
    "text, pieces",
    [("", []), ("a bb ccc", ["a bb", "ccc"]), ("tremendous a", ["tremendous", "a"])],
)
def test_split_for_typing(text, pieces):
    assert split_for_typing(text, 4) == pieces


@pytest.mark.parametrize("save", [True, False])
def test_stream_audio_is_saved_only_when_asked(tmp_path, save):
    folder = tmp_path / "streams"
    app = create_app(settings(save_stream_audio=save, stream_audio_dir=folder), FakeProvider())
    with TestClient(app) as client, client.websocket_connect(STREAM, headers=AUTH) as socket:
        socket.receive_json()
        socket.send_bytes(b"\x01\x00" * 100)
        socket.send_bytes(b"\x02\x00" * 50)
        socket.send_json({"type": "stop"})
        assert socket.receive_json()["text"] == "got 300"
        socket.receive_json()
    if not save:
        assert not folder.exists()
        return
    (path,) = folder.glob("*.wav")
    with wave.open(str(path), "rb") as reader:
        assert reader.getframerate() == 16000
        assert reader.readframes(1000) == b"\x01\x00" * 100 + b"\x02\x00" * 50


def test_stream_idle_timeout():
    app = create_app(settings(stream_idle_timeout_s=0.05), FakeProvider())
    with TestClient(app) as client, client.websocket_connect(STREAM, headers=AUTH) as socket:
        socket.receive_json()
        assert socket.receive_json()["code"] == "timeout"


@pytest.mark.parametrize(
    "raw, expected",
    [
        ("  Hello,   world. ", "Hello, world."),
        ("“Café” — naïve", '"Cafe" - naive'),
        ("line one\nline two\ttab", "line one line two tab"),
        ("你好 \U0001f600 ok", "ok"),
        ("bell\x07 del\x7f", "bell del"),
    ],
)
def test_clean_for_typing(raw, expected):
    assert clean_for_typing(raw) == expected


@pytest.mark.parametrize(
    "query, options, stretch",
    [
        ("?mode=dictation", {}, 28000),
        ("?mode=dictation", {"dictation_stretch_ms": 0}, None),
        ("?mode=live", {}, None),
    ],
)
def test_only_dictation_is_transcribed_in_long_stretches(query, options, stretch):
    provider = TalkativeProvider()
    with TestClient(create_app(settings(**options), provider)) as client:
        with client.websocket_connect(STREAM + query, headers=AUTH) as socket:
            socket.receive_json()
            socket.send_json({"type": "stop"})
            while socket.receive_json()["type"] != "done":
                pass
    assert provider.stretch_ms == stretch
