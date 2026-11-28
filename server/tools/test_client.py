"""Act like the device: call the server's file and streaming endpoints.

The server must already be running. Examples, from the server folder:

    python tools/test_client.py info
    python tools/test_client.py file testdata/single.mp3
    python tools/test_client.py stream testdata/phrases.wav
"""

import argparse
import asyncio
import json
import sys
import time
import wave
from pathlib import Path

import httpx
import websockets

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
from app.config import get_settings  # noqa: E402

CHUNK_MS = 32
UPLOAD_CHUNK_BYTES = 1024


def call_info(base: str, headers: dict) -> int:
    response = httpx.get(f"{base}/api/v1/info", headers=headers, timeout=10)
    print(response.status_code, response.text)
    return 0 if response.is_success else 1


def call_file(base: str, headers: dict, path: Path) -> int:
    def chunks():
        with path.open("rb") as source:
            while chunk := source.read(UPLOAD_CHUNK_BYTES):
                yield chunk

    content_type = "audio/mpeg" if path.suffix.lower() == ".mp3" else "audio/wav"
    started = time.perf_counter()
    response = httpx.post(
        f"{base}/api/v1/transcribe",
        headers={**headers, "Content-Type": content_type, "Content-Length": str(path.stat().st_size)},
        content=chunks(),
        timeout=120,
    )
    elapsed = time.perf_counter() - started
    print(f"HTTP {response.status_code} after {elapsed:.2f} s")
    print(response.text)
    return 0 if response.is_success else 1


async def call_stream(base: str, headers: dict, path: Path, speed: float) -> int:
    with wave.open(str(path), "rb") as reader:
        shape = (reader.getframerate(), reader.getnchannels(), reader.getsampwidth())
        if shape != (16000, 1, 2):
            print(f"Need 16 kHz mono 16-bit WAV, got rate/channels/width {shape}")
            return 1
        pcm = reader.readframes(reader.getnframes())

    url = base.replace("http", "ws", 1) + "/api/v1/transcribe/stream"
    chunk_bytes = 16000 * 2 * CHUNK_MS // 1000
    started = time.perf_counter()
    released = None

    def stamp() -> str:
        return f"[{time.perf_counter() - started:6.2f} s]"

    async with websockets.connect(url, additional_headers=headers) as socket:

        async def send() -> None:
            nonlocal released
            await socket.send(json.dumps({"type": "start", "sample_rate": 16000, "channels": 1, "format": "pcm_s16le"}))
            clock = time.perf_counter()
            for number, offset in enumerate(range(0, len(pcm), chunk_bytes)):
                await socket.send(pcm[offset : offset + chunk_bytes])
                due = clock + (number + 1) * CHUNK_MS / 1000 / speed
                await asyncio.sleep(max(0, due - time.perf_counter()))
            released = time.perf_counter()
            print(f"{stamp()} sent stop ({len(pcm) / 32000:.2f} s of audio)")
            await socket.send(json.dumps({"type": "stop"}))

        sender = asyncio.create_task(send())
        status = 1
        try:
            async for raw in socket:
                message = json.loads(raw)
                print(f"{stamp()} {message}")
                if message["type"] == "done":
                    status = 0
                    if released:
                        print(f"Finished {time.perf_counter() - released:.2f} s after release")
        finally:
            sender.cancel()
            await asyncio.gather(sender, return_exceptions=True)
    return status


def main() -> int:
    settings = get_settings()
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("mode", choices=["info", "file", "stream"])
    parser.add_argument("path", nargs="?", type=Path)
    parser.add_argument("--url", default=f"http://127.0.0.1:{settings.port}")
    parser.add_argument("--token", default=settings.token, help="defaults to APP_TOKEN from .env")
    parser.add_argument("--speed", type=float, default=1.0, help="stream speed, 1.0 is real time")
    args = parser.parse_args()
    headers = {"Authorization": f"Bearer {args.token}"}

    if args.mode != "info" and (args.path is None or not args.path.is_file()):
        parser.error("give the path of an existing audio file")
    try:
        if args.mode == "info":
            return call_info(args.url, headers)
        if args.mode == "file":
            return call_file(args.url, headers, args.path)
        return asyncio.run(call_stream(args.url, headers, args.path, args.speed))
    except (httpx.HTTPError, OSError, websockets.WebSocketException) as error:
        print(f"Request failed: {type(error).__name__}: {error}")
        return 1


if __name__ == "__main__":
    sys.exit(main())
