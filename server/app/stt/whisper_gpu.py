"""Whisper on this computer's graphics card, through whisper.cpp (Vulkan).

faster-whisper cannot use an AMD card on Windows, so this runs whisper.cpp's
own small server, `whisper-server`, as a separate program. This provider starts
it with the server and stops it again; it listens on this computer only.
Install both files with tools/setup_whisper_gpu.py.
"""

import asyncio
import io
import logging
import re
import socket
import subprocess
import time
import wave
from pathlib import Path

import httpx

from ..config import Settings
from .base import CHANNELS, SAMPLE_RATE, SAMPLE_WIDTH, STTError, Transcript
from .childprocess import end_with_parent
from .segmented import SegmentedProvider

log = logging.getLogger(__name__)

_PATH = "/v1/audio/transcriptions"
_START_LIMIT_S = 120.0
_REPLY_LIMIT_S = 60.0
# Notes such as [BLANK_AUDIO] that the engine writes for sound without words.
_ANNOTATION = re.compile(r"\[[A-Z][A-Z _]*\]")


class WhisperGpuProvider(SegmentedProvider):
    name = "whisper_gpu"
    label = "Whisper GPU"

    def __init__(
        self, settings: Settings, transport: httpx.AsyncBaseTransport | None = None
    ) -> None:
        super().__init__(settings)
        self._program = settings.whisper_gpu_program
        self._model = settings.whisper_gpu_model
        self._port = settings.whisper_gpu_port
        # With a stand-in engine (tests) there is nothing to install or start.
        self._starts_engine = transport is None
        if self._starts_engine:
            for path in (self._program, self._model):
                if not path.is_file():
                    raise ValueError(f"{path} is missing. Run tools/setup_whisper_gpu.py")
        self._process: subprocess.Popen | None = None
        self._client = httpx.AsyncClient(
            base_url=f"http://127.0.0.1:{self._port}",
            timeout=_REPLY_LIMIT_S,
            transport=transport,
            trust_env=False,  # never through a proxy
        )

    def info(self) -> dict:
        return {"provider": self.name, "model": self._model.stem, "device": "gpu (vulkan)"}

    def command(self) -> list[str]:
        s = self._settings
        return [
            str(self._program), "-m", str(self._model),
            "--host", "127.0.0.1", "--port", str(self._port),
            "--inference-path", _PATH, "-l", "en", "-bs", str(s.whisper_beam_size),
        ]

    async def load(self) -> None:
        if not self._starts_engine:
            return
        if _answers(self._port):
            raise RuntimeError(
                f"Port {self._port} is already in use. Close the other server, or a "
                "whisper-server left running, or set APP_WHISPER_GPU_PORT")
        log_file = self._model.parent / "server.log"
        log.info("Starting whisper-server with %s (log: %s)", self._model.name, log_file)
        started = time.perf_counter()
        with log_file.open("wb") as output:
            self._process = subprocess.Popen(
                self.command(), cwd=self._program.parent, stdout=output, stderr=subprocess.STDOUT)
        # Held so the engine ends with the server, even if the server is killed.
        self._job = end_with_parent(self._process)
        try:
            await self._wait_until_ready(started, log_file)
        except BaseException:
            self._stop_engine()
            raise
        log.info("Whisper on the graphics card ready in %.1f s", time.perf_counter() - started)

    async def _wait_until_ready(self, started: float, log_file: Path) -> None:
        while True:
            if (code := self._process.poll()) is not None:
                raise STTError(f"whisper-server stopped with code {code}. See {log_file}")
            if _answers(self._port):
                # The first request is slow, so make it now.
                await self.transcribe_pcm(bytes(SAMPLE_RATE * SAMPLE_WIDTH))
                return
            if time.perf_counter() - started > _START_LIMIT_S:
                raise STTError(f"whisper-server did not start. See {log_file}")
            await asyncio.sleep(0.25)

    def _stop_engine(self) -> None:
        process, self._process = self._process, None
        if process is None or process.poll() is not None:
            return
        process.terminate()
        try:
            process.wait(timeout=10)
        except subprocess.TimeoutExpired:
            process.kill()

    async def close(self) -> None:
        await self._client.aclose()
        await asyncio.to_thread(self._stop_engine)

    async def transcribe_pcm(self, pcm: bytes) -> str:
        buffer = io.BytesIO()
        with wave.open(buffer, "wb") as writer:
            writer.setnchannels(CHANNELS)
            writer.setsampwidth(SAMPLE_WIDTH)
            writer.setframerate(SAMPLE_RATE)
            writer.writeframes(pcm)
        try:
            response = await self._client.post(
                _PATH,
                files={"file": ("phrase.wav", buffer.getvalue(), "audio/wav")},
                data={"response_format": "json", "temperature": "0.0"},
            )
            response.raise_for_status()
            text = response.json()["text"]
            return " ".join(_ANNOTATION.sub(" ", text).split())
        except (httpx.HTTPError, ValueError, KeyError, TypeError) as error:
            raise STTError(
                f"The Whisper engine on the graphics card failed ({type(error).__name__})"
            ) from error

    async def transcribe_file(self, path: Path) -> Transcript:
        pcm, duration_ms, has_speech = await asyncio.to_thread(self.read_speech, path)
        # Whisper invents words for silence, so silence is not sent.
        text = await self.transcribe_pcm(pcm) if has_speech else ""
        return Transcript(text=text, duration_ms=duration_ms)


def _answers(port: int) -> bool:
    try:
        with socket.create_connection(("127.0.0.1", port), timeout=0.5):
            return True
    except OSError:
        return False
