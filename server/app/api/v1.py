"""API version 1. The contract is documented in server/API.md.

Nothing here depends on which speech-to-text provider is configured.
"""

import asyncio
import json
import logging
import tempfile
import time
from collections.abc import AsyncIterator
from pathlib import Path

from fastapi import APIRouter, Depends, Request, WebSocket, WebSocketDisconnect
from starlette.requests import ClientDisconnect

from .. import API_VERSION
from ..auth import is_authorized
from ..errors import ApiError
from ..recorder import save_to_wav
from ..stt import AudioDecodeError, STTError, STTProvider
from ..stt.base import CHANNELS, SAMPLE_RATE, SAMPLE_WIDTH, STREAM_FORMAT
from ..textclean import clean_for_typing

log = logging.getLogger(__name__)
router = APIRouter(prefix=f"/api/{API_VERSION}")


def require_token(request: Request) -> None:
    if not is_authorized(request.headers.get("authorization"), request.app.state.settings):
        raise ApiError(401, "unauthorized", "Missing or wrong token")


@router.get("/health")
async def health() -> dict:
    return {"status": "ok", "api": API_VERSION}


@router.get("/info", dependencies=[Depends(require_token)])
async def info(request: Request) -> dict:
    state = request.app.state
    return {
        "api": API_VERSION,
        "product": state.settings.product_name,
        "machine": state.machine.name,
        "stt": state.provider.info(),
    }


async def _save_body(request: Request, target: Path, limit: int) -> int:
    size = 0
    with target.open("wb") as output:
        async for chunk in request.stream():
            size += len(chunk)
            if size > limit:
                raise ApiError(413, "too_large", f"Upload is over {limit} bytes")
            output.write(chunk)
    return size


@router.post("/transcribe", dependencies=[Depends(require_token)])
async def transcribe(request: Request) -> dict:
    """The request body is the audio file itself (not a multipart form)."""
    state = request.app.state
    provider: STTProvider = state.provider
    content_type = request.headers.get("content-type", "").lower()
    if content_type.startswith(("multipart/", "application/x-www-form-urlencoded")):
        raise ApiError(415, "unsupported_media_type", "Send the raw audio file as the body")

    with tempfile.TemporaryDirectory(prefix="stt-") as folder:
        path = Path(folder) / "upload.audio"
        try:
            size = await _save_body(request, path, state.settings.max_upload_bytes)
        except ClientDisconnect:
            log.warning("Client disconnected during upload")
            raise ApiError(400, "incomplete_upload", "Upload was interrupted") from None
        if size == 0:
            raise ApiError(400, "empty_audio", "The request body is empty")

        started = time.perf_counter()
        try:
            result = await provider.transcribe_file(path)
        except AudioDecodeError as error:
            log.warning("Bad audio upload (%d bytes): %s", size, error)
            raise ApiError(400, "bad_audio", str(error)) from error
        except STTError as error:
            log.exception("Transcription failed")
            raise ApiError(502, "stt_failed", str(error)) from error

    processing_ms = round((time.perf_counter() - started) * 1000)
    text = clean_for_typing(result.text)
    log.info(
        "File: %d bytes, %d ms audio, %d ms processing, %d characters",
        size, result.duration_ms, processing_ms, len(text),
    )
    return {
        "text": text,
        "duration_ms": result.duration_ms,
        "processing_ms": processing_ms,
        "machine": state.machine.name,
    }


class _StreamAbort(Exception):
    def __init__(self, code: str, message: str) -> None:
        super().__init__(message)
        self.code = code
        self.message = message


def _check_start(message: dict) -> None:
    expected = {"sample_rate": SAMPLE_RATE, "channels": CHANNELS, "format": STREAM_FORMAT}
    for key, value in expected.items():
        if message.get(key, value) != value:
            raise _StreamAbort("unsupported_format", f"{key} must be {value}")


async def _receive_audio(websocket: WebSocket, idle_timeout: float, max_bytes: int) -> AsyncIterator[bytes]:
    """Yield audio until the client says stop."""
    received = 0
    while True:
        try:
            message = await asyncio.wait_for(websocket.receive(), idle_timeout)
        except TimeoutError:
            raise _StreamAbort("timeout", "No audio or stop message received") from None

        if message["type"] == "websocket.disconnect":
            raise WebSocketDisconnect(message.get("code", 1006))

        if (chunk := message.get("bytes")) is not None:
            received += len(chunk)
            if received > max_bytes:
                raise _StreamAbort("too_long", "The stream is longer than allowed")
            yield chunk
            continue

        try:
            control = json.loads(message.get("text") or "")
            kind = control["type"]
        except (ValueError, TypeError, KeyError):
            raise _StreamAbort("bad_message", "Control messages must be JSON with a type") from None
        if kind == "stop":
            log.info("Stream stop after %.1f s of audio", received / (SAMPLE_RATE * SAMPLE_WIDTH))
            return
        if kind != "start":
            raise _StreamAbort("bad_message", f"Unknown message type: {kind}")
        _check_start(control)


@router.websocket("/transcribe/stream")
async def transcribe_stream(websocket: WebSocket) -> None:
    state = websocket.app.state
    settings = state.settings
    if not is_authorized(websocket.headers.get("authorization"), settings):
        log.warning("Rejected stream: missing or wrong token")
        await websocket.close(code=1008)  # the client sees HTTP 403
        return

    await websocket.accept()
    log.info("Stream opened")
    count = 0
    try:
        await websocket.send_json(
            {
                "type": "ready",
                "sample_rate": SAMPLE_RATE,
                "channels": CHANNELS,
                "format": STREAM_FORMAT,
                "machine": state.machine.name,
            }
        )
        audio = _receive_audio(
            websocket,
            settings.stream_idle_timeout_s,
            settings.max_stream_seconds * SAMPLE_RATE * SAMPLE_WIDTH,
        )
        if settings.save_stream_audio:
            audio = save_to_wav(audio, settings.stream_audio_dir)
        async for segment in state.provider.transcribe_stream(audio):
            text = clean_for_typing(segment.text)
            if not text:
                continue
            await websocket.send_json(
                {
                    "type": "transcript",
                    "final": True,
                    "seq": count,
                    "text": text,
                    "start_ms": segment.start_ms,
                    "end_ms": segment.end_ms,
                }
            )
            count += 1
        await websocket.send_json({"type": "done", "segments": count})
        await websocket.close(code=1000)
        log.info("Stream done: %d phrase(s)", count)
    except WebSocketDisconnect:
        log.warning("Client disconnected before the stream finished")
    except _StreamAbort as error:
        log.warning("Stream aborted: %s", error.message)
        await _fail(websocket, error.code, error.message, 1008)
    except STTError as error:
        log.exception("Stream transcription failed")
        await _fail(websocket, "stt_failed", str(error), 1011)
    except Exception:
        log.exception("Unexpected stream error")
        await _fail(websocket, "internal_error", "Unexpected server error", 1011)


async def _fail(websocket: WebSocket, code: str, message: str, close_code: int) -> None:
    try:
        await websocket.send_json({"type": "error", "code": code, "message": message})
        await websocket.close(code=close_code)
    except (WebSocketDisconnect, RuntimeError):
        pass  # the client is already gone
