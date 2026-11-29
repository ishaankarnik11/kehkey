"""API contract tests with a fake provider (no model needed)."""

import wave
from pathlib import Path

import pytest
from fastapi.testclient import TestClient
from starlette.websockets import WebSocketDisconnect

from app.config import Settings
from app.main import create_app
from app.stt import AudioDecodeError, Segment, STTError, STTProvider, Transcript
from app.textclean import clean_for_typing

TOKEN = "test-token"
AUTH = {"Authorization": f"Bearer {TOKEN}"}
STREAM = "/api/v1/transcribe/stream"


class FakeProvider(STTProvider):
    name = "fake"

    async def transcribe_file(self, path: Path) -> Transcript:
        data = path.read_bytes()
        if data == b"garbage":
            raise AudioDecodeError("Could not decode the audio file")
        if data == b"crash":
            raise STTError("boom")
        return Transcript(text=f" It’s {len(data)} bytes…\n", duration_ms=1)

    async def transcribe_stream(self, audio):
        total = 0
        async for chunk in audio:
            if chunk == b"crash":
                raise STTError("boom")
            total += len(chunk)
        yield Segment(text="\U0001f600", start_ms=0, end_ms=1)  # nothing typeable
        yield Segment(text=f"got {total}", start_ms=0, end_ms=2)


def settings(**kwargs) -> Settings:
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
