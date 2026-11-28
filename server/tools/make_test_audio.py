"""Create synthetic speech test clips with the operating system's voice.

Writes to server/testdata/. Needs ffmpeg on PATH. Works on Windows and macOS.

    .venv/Scripts/python.exe tools/make_test_audio.py     (Windows)
    .venv/bin/python tools/make_test_audio.py             (macOS)
"""

import os
import platform
import shutil
import subprocess
import sys
import tempfile
import wave
from pathlib import Path

OUTPUT_DIR = Path(__file__).resolve().parent.parent / "testdata"
SINGLE_PHRASE = "This is a test of my voice keyboard."
PHRASES = [
    SINGLE_PHRASE,
    "The quick brown fox jumps over the lazy dog.",
    "Please send the report on Friday morning.",
]
PAUSE_SECONDS = 1.2
RATE = 16000


def speak(text: str, target: Path) -> None:
    system = platform.system()
    if system == "Windows":
        script = (
            "Add-Type -AssemblyName System.Speech; "
            "$s = New-Object System.Speech.Synthesis.SpeechSynthesizer; "
            "$s.SetOutputToWaveFile($env:TTS_OUT); $s.Speak($env:TTS_TEXT); $s.Dispose()"
        )
        command = ["powershell", "-NoProfile", "-NonInteractive", "-Command", script]
    elif system == "Darwin":
        command = ["say", "-o", str(target.with_suffix(".aiff")), text]
        target = target.with_suffix(".aiff")
    else:
        sys.exit("No text-to-speech available. Use your own recording instead.")
    env = {**os.environ, "TTS_OUT": str(target), "TTS_TEXT": text}
    subprocess.run(command, check=True, env=env)


def ffmpeg(*args: str) -> None:
    subprocess.run(["ffmpeg", "-y", "-loglevel", "error", *args], check=True)


def to_pcm(source: Path) -> bytes:
    target = source.with_suffix(".16k.wav")
    ffmpeg("-i", str(source), "-ar", str(RATE), "-ac", "1", "-c:a", "pcm_s16le", str(target))
    with wave.open(str(target), "rb") as reader:
        return reader.readframes(reader.getnframes())


def write_wav(path: Path, pcm: bytes) -> None:
    with wave.open(str(path), "wb") as writer:
        writer.setnchannels(1)
        writer.setsampwidth(2)
        writer.setframerate(RATE)
        writer.writeframes(pcm)


def main() -> None:
    if not shutil.which("ffmpeg"):
        sys.exit("ffmpeg is not on PATH. Open a new terminal after installing it.")
    OUTPUT_DIR.mkdir(exist_ok=True)
    pause = bytes(int(PAUSE_SECONDS * RATE) * 2)

    with tempfile.TemporaryDirectory() as folder:
        clips = []
        for number, text in enumerate(PHRASES):
            raw = Path(folder) / f"phrase{number}.wav"
            speak(text, raw)
            spoken = raw if raw.exists() else raw.with_suffix(".aiff")
            clips.append(to_pcm(spoken))

    write_wav(OUTPUT_DIR / "single.wav", clips[0])
    write_wav(OUTPUT_DIR / "phrases.wav", pause.join(clips))
    for name in ("single", "phrases"):
        ffmpeg(
            "-i", str(OUTPUT_DIR / f"{name}.wav"),
            "-ar", str(RATE), "-ac", "1", "-c:a", "libmp3lame", "-b:a", "32k",
            str(OUTPUT_DIR / f"{name}.mp3"),
        )
    for path in sorted(OUTPUT_DIR.iterdir()):
        print(f"{path.name:14} {path.stat().st_size:>8} bytes")


if __name__ == "__main__":
    main()
