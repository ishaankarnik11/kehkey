"""API version 1. The contract is documented in server/API.md.

Nothing here depends on which speech-to-text providers are configured.
"""

import asyncio
import json
import logging
import tempfile
import time
from datetime import datetime
from collections.abc import AsyncIterator
from pathlib import Path

from fastapi import APIRouter, Depends, Request, WebSocket, WebSocketDisconnect
from starlette.requests import ClientDisconnect

from .. import API_VERSION
from ..auth import is_authorized
from ..config import Settings
from ..errors import ApiError
from ..recorder import save_to_wav
from ..refine import Refiner, trace
from ..refine.record import record_pair
from ..stt import AudioDecodeError, STTError, STTProvider
from ..stt.base import CHANNELS, SAMPLE_RATE, SAMPLE_WIDTH, STREAM_FORMAT
from ..textclean import clean_for_typing, split_for_typing

log = logging.getLogger(__name__)
router = APIRouter(prefix=f"/api/{API_VERSION}")

# live: each phrase is sent as soon as it is transcribed.
# dictation: the whole text is sent once the speaker has stopped.
STREAM_MODES = ("live", "dictation")


def require_token(request: Request) -> None:
    if not is_authorized(request.headers.get("authorization"), request.app.state.settings):
        raise ApiError(401, "unauthorized", "Missing or wrong token")


@router.get("/health")
async def health() -> dict:
    return {"status": "ok", "api": API_VERSION}


@router.get("/info", dependencies=[Depends(require_token)])
async def info(request: Request) -> dict:
    state = request.app.state
    default: STTProvider = state.providers.default
    return {
        "api": API_VERSION,
        "product": state.settings.product_name,
        "machine": state.machine.name,
        # The cleanup levels for dictation that a device may choose.
        "refine": {"default": state.refiners.default.level, "choices": state.refiners.levels()},
        "stt": {
            **default.info(),
            "label": default.label,
            "currency": default.currency,
            "choices": [
                {"id": p.name, "label": p.label, "currency": p.currency}
                for p in state.providers.offered()
            ],
        },
    }


def _charge(provider: STTProvider, billed_seconds: int) -> dict:
    return {
        "billed_seconds": billed_seconds,
        "amount": provider.cost(billed_seconds),
        "currency": provider.currency,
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
    wanted = request.query_params.get("provider")
    provider: STTProvider | None = state.providers.get(wanted)
    if provider is None:
        raise ApiError(400, "unknown_provider", f"This server does not offer '{wanted}'")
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
    charge = _charge(provider, result.billed_seconds)
    log.info(
        "File: %d bytes, %d ms audio, %d ms processing, %d characters, cost %.4f %s",
        size, result.duration_ms, processing_ms, len(text), charge["amount"], provider.currency or "(free)",
    )
    return {
        "text": text,
        "duration_ms": result.duration_ms,
        "processing_ms": processing_ms,
        "machine": state.machine.name,
        "cost": charge,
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
    wanted = websocket.query_params.get("provider")
    provider: STTProvider | None = state.providers.get(wanted)
    if provider is None:
        log.warning("Stream refused: %r is not offered", wanted)
        await _fail(websocket, "unknown_provider", f"This server does not offer '{wanted}'", 1008)
        return
    mode = websocket.query_params.get("mode") or STREAM_MODES[0]
    if mode not in STREAM_MODES:
        log.warning("Stream refused: unknown mode %r", mode)
        await _fail(websocket, "unknown_mode", f"This server has no mode '{mode}'", 1008)
        return
    level = websocket.query_params.get("refine")
    refiner: Refiner | None = state.refiners.get(level)
    if refiner is None:
        log.warning("Stream refused: cleanup level %r is not offered", level)
        await _fail(websocket, "unknown_refine", f"This server has no cleanup '{level}'", 1008)
        return
    # Only a device that can start a new line may be sent one.
    new_lines = websocket.query_params.get("newlines") == "1"
    log.info("Stream opened for %s, %s", provider.name, mode)
    count = 0
    billed = 0
    held: list[tuple[str, int, int]] = []  # dictation: phrases not yet sent

    async def send_text(text: str, start_ms: int, end_ms: int) -> None:
        nonlocal count
        await websocket.send_json(
            {
                "type": "transcript",
                "final": True,
                "seq": count,
                "text": text,
                "start_ms": start_ms,
                "end_ms": end_ms,
            }
        )
        count += 1

    async def send_held() -> None:
        """Send everything dictated, as one block of text."""
        if not held:
            return
        # The whole text in one place, so it can be cleaned up as a whole.
        block = " ".join(text for text, _, _ in held)
        start_ms, end_ms = held[0][1], held[-1][2]
        held.clear()
        block = await _refine(refiner, block, settings, new_lines and settings.refine_lists)
        for piece in split_for_typing(block, settings.dictation_piece_chars):
            await send_text(piece, start_ms, end_ms)

    async def fail(code: str, message: str, close_code: int) -> None:
        # What was understood before the failure is not thrown away.
        try:
            await send_held()
        except (WebSocketDisconnect, RuntimeError):
            pass
        await _fail(websocket, code, message, close_code)

    try:
        await websocket.send_json(
            {
                "type": "ready",
                "sample_rate": SAMPLE_RATE,
                "channels": CHANNELS,
                "format": STREAM_FORMAT,
                "machine": state.machine.name,
                "provider": provider.name,
                "service": provider.label,
                "currency": provider.currency,
                "mode": mode,
                "refine": refiner.level if mode == "dictation" else "off",
            }
        )
        if mode == "dictation":
            state.refiners.warm(refiner)  # while the speaker talks
        audio = _receive_audio(
            websocket,
            settings.stream_idle_timeout_s,
            settings.max_stream_seconds * SAMPLE_RATE * SAMPLE_WIDTH,
        )
        if settings.save_stream_audio:
            audio = save_to_wav(audio, settings.stream_audio_dir)
        stretch = settings.dictation_stretch_ms if mode == "dictation" else 0
        async for segment in provider.transcribe_stream(audio, stretch or None):
            if segment.billed_seconds:
                # Sent at once, so the device counts it even if the stream fails later.
                billed += segment.billed_seconds
                await websocket.send_json({"type": "usage", **_charge(provider, segment.billed_seconds)})
            text = clean_for_typing(segment.text)
            if not text:
                continue
            if mode == "dictation":
                held.append((text, segment.start_ms, segment.end_ms))
            else:
                await send_text(text, segment.start_ms, segment.end_ms)
        await send_held()
        await websocket.send_json({"type": "done", "segments": count})
        await websocket.close(code=1000)
        log.info(
            "Stream done: %d message(s) of text, cost %.4f %s",
            count, provider.cost(billed), provider.currency or "(free)",
        )
    except WebSocketDisconnect:
        log.warning("Client disconnected before the stream finished")
    except _StreamAbort as error:
        log.warning("Stream aborted: %s", error.message)
        await fail(error.code, error.message, 1008)
    except STTError as error:
        log.exception("Stream transcription failed")
        await fail("stt_failed", str(error), 1011)
    except Exception:
        log.exception("Unexpected stream error")
        await fail("internal_error", "Unexpected server error", 1011)


async def _refine(refiner: Refiner, text: str, settings: Settings, lists: bool) -> str:
    """The cleaned-up text, or the text as it was if anything goes wrong."""
    if refiner.level == "off":
        return text
    started = time.perf_counter()
    try:
        result = await refiner.refine(text, lists)
        refined = clean_for_typing(result.text, keep_new_lines=lists)
    except Exception:
        log.exception("Refinement failed, typing the text as dictated")
        return text
    log.info(
        "Refined in %d ms: %d -> %d characters, changed by %s%s",
        round((time.perf_counter() - started) * 1000), len(text), len(refined),
        ", ".join(result.steps) or "nothing",
        f", refused: {'; '.join(result.rejected)}" if result.rejected else "",
    )
    elapsed = round(time.perf_counter() - started, 3)
    nodes = list(result.trace) if settings.refine_record else trace.without_words(result.trace)
    log.info("Steps: %s", trace.summary(nodes) or "none")
    if settings.refine_trace:
        trace.append(settings.refine_trace_file, {
            "time": datetime.now().isoformat(timespec="seconds"), "level": refiner.level,
            "lists": lists, "review": settings.refine_review, "seconds": elapsed,
            "characters": [len(text), len(refined)], "nodes": nodes,
        })
    if settings.refine_record:
        record_pair(settings.refine_record_file, text, refined, result)
    return refined or text


async def _fail(websocket: WebSocket, code: str, message: str, close_code: int) -> None:
    try:
        await websocket.send_json({"type": "error", "code": code, "message": message})
        await websocket.close(code=close_code)
    except (WebSocketDisconnect, RuntimeError):
        pass  # the client is already gone
