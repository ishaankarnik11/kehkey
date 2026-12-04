"""Whisper on the graphics card, with a stand-in for the engine (no GPU needed)."""

import asyncio
import socket
import subprocess
import sys
import time
from pathlib import Path

import httpx
import pytest

from app.stt import STTError, create_provider
from app.stt.choices import create_providers
from app.stt.whisper_gpu import WhisperGpuProvider
from test_api import settings

SECOND = bytes(32000)

# A stand-in whisper-server: answers every upload with the same words.
ENGINE = """
import http.server, sys
class Handler(http.server.BaseHTTPRequestHandler):
    def do_POST(self):
        self.rfile.read(int(self.headers["Content-Length"]))
        body = b'{"text": " it works "}'
        self.send_response(200)
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)
    def log_message(self, *args):
        pass
http.server.HTTPServer(("127.0.0.1", int(sys.argv[1])), Handler).serve_forever()
"""


def free_port() -> int:
    with socket.socket() as probe:
        probe.bind(("127.0.0.1", 0))
        return probe.getsockname()[1]


@pytest.fixture
def installed(tmp_path):
    for name in ("whisper-server", "model.bin"):
        (tmp_path / name).write_bytes(b"x")
    return dict(
        stt_provider="whisper_gpu", whisper_gpu_program=tmp_path / "whisper-server",
        whisper_gpu_model=tmp_path / "model.bin", whisper_gpu_port=free_port())


def test_offered_only_when_installed(tmp_path, installed):
    missing = {**installed, "whisper_gpu_program": tmp_path / "nothing"}
    with pytest.raises(ValueError, match="setup_whisper_gpu"):
        create_provider(settings(**missing))
    choices = "whisper_local,whisper_gpu"
    for options, offered in ((missing, ["whisper_local"]),
                             (installed, ["whisper_local", "whisper_gpu"])):
        options = {**options, "stt_provider": "whisper_local", "stt_choices": choices}
        assert [p.name for p in create_providers(settings(**options)).offered()] == offered
    # The device screen has room for 12 characters, its list for 16.
    assert len(WhisperGpuProvider.label) <= 12 and len(WhisperGpuProvider.name) <= 16


def stand_in(handler) -> WhisperGpuProvider:
    return WhisperGpuProvider(settings(), httpx.MockTransport(handler))


def test_sends_wav_and_cleans_the_reply():
    seen = []

    def answer(request):
        seen.append((request.url.path, request.content))
        return httpx.Response(200, json={"text": " Hello\n [BLANK_AUDIO] there (twice). \n"})

    provider = stand_in(answer)
    assert asyncio.run(provider.transcribe_pcm(SECOND)) == "Hello there (twice)."
    path, body = seen[0]
    assert path == "/v1/audio/transcriptions" and b"RIFF" in body and b"audio/wav" in body
    assert provider.cost(100) == 0 and provider.currency == ""


@pytest.mark.parametrize(
    "response", [httpx.Response(500), httpx.Response(200, json={}), httpx.Response(200, text="no")])
def test_engine_failures_are_reported(response):
    with pytest.raises(STTError, match="graphics card"):
        asyncio.run(stand_in(lambda _: response).transcribe_pcm(SECOND))


def test_starts_and_stops_its_engine(installed):
    class Provider(WhisperGpuProvider):
        def command(self):
            return [sys.executable, "-c", ENGINE, str(installed["whisper_gpu_port"])]

    async def run():
        provider = Provider(settings(**installed))
        await provider.load()
        process = provider._process
        try:
            assert await provider.transcribe_pcm(SECOND) == "it works"
            # A second engine cannot take the same port.
            with pytest.raises(RuntimeError, match="already in use"):
                await Provider(settings(**installed)).load()
        finally:
            await provider.close()
        assert process.poll() is not None

    asyncio.run(run())


@pytest.mark.skipif(sys.platform != "win32", reason="Windows job objects")
def test_the_helper_ends_even_if_the_server_is_killed(tmp_path):
    """A parent starts a long-running helper, then is killed without warning."""
    parent_code = (
        "import subprocess, sys, time\n"
        f"sys.path.insert(0, {str(Path(__file__).resolve().parent.parent)!r})\n"
        "from app.stt.childprocess import end_with_parent\n"
        "child = subprocess.Popen([sys.executable, '-c', 'import time; time.sleep(60)'])\n"
        "job = end_with_parent(child)\n"
        "print(child.pid, flush=True)\n"
        "time.sleep(60)\n"
    )
    parent = subprocess.Popen(
        [sys.executable, "-c", parent_code], stdout=subprocess.PIPE, text=True)
    try:
        child = int(parent.stdout.readline())
        assert _running(child)
    finally:
        parent.kill()
        parent.wait(timeout=10)
    deadline = time.monotonic() + 10
    while _running(child) and time.monotonic() < deadline:
        time.sleep(0.1)
    assert not _running(child)


def _running(pid: int) -> bool:
    listed = subprocess.run(
        ["tasklist", "/FI", f"PID eq {pid}", "/FO", "CSV", "/NH"], capture_output=True, text=True)
    return f'"{pid}"' in listed.stdout


def test_an_engine_that_will_not_start_is_reported(installed):
    class Provider(WhisperGpuProvider):
        def command(self):
            return [sys.executable, "-c", "raise SystemExit(3)"]

    provider = Provider(settings(**installed))
    with pytest.raises(STTError, match="code 3"):
        asyncio.run(provider.load())
    assert provider._process is None
