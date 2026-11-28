"""Compare Whisper model sizes on this computer.

    python tools/benchmark.py testdata/single.wav testdata/phrases.wav

Downloads any model that is not cached yet.
"""

import argparse
import sys
import time
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from faster_whisper import WhisperModel  # noqa: E402
from faster_whisper.audio import decode_audio  # noqa: E402

from app.machine import describe, format_banner  # noqa: E402


def transcribe(model: WhisperModel, audio, beam: int) -> str:
    segments, _ = model.transcribe(
        audio,
        language="en",
        beam_size=beam,
        vad_filter=True,
        condition_on_previous_text=False,
        without_timestamps=True,
    )
    return " ".join(s.text.strip() for s in segments)


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("files", nargs="+", type=Path)
    parser.add_argument("--models", nargs="+", default=["base.en", "small.en"])
    parser.add_argument("--threads", nargs="+", type=int, default=[4, 8, 16])
    parser.add_argument("--beams", nargs="+", type=int, default=[1, 5])
    parser.add_argument("--repeat", type=int, default=3)
    args = parser.parse_args()

    print(format_banner(describe()))
    clips = {f.name: decode_audio(str(f), sampling_rate=16000) for f in args.files}
    print(f"\n{'model':10} {'threads':>7} {'beam':>4} {'file':14} {'audio s':>7} {'best s':>6}")
    texts: dict = {}
    for name in args.models:
        for threads in args.threads:
            model = WhisperModel(name, device="cpu", compute_type="int8", cpu_threads=threads)
            transcribe(model, next(iter(clips.values())), 1)  # warm up
            for beam in args.beams:
                for file_name, audio in clips.items():
                    best = float("inf")
                    for _ in range(args.repeat):
                        started = time.perf_counter()
                        text = transcribe(model, audio, beam)
                        best = min(best, time.perf_counter() - started)
                    texts[(name, beam, file_name)] = text
                    print(f"{name:10} {threads:>7} {beam:>4} {file_name:14} {len(audio) / 16000:>7.2f} {best:>6.2f}")

    print("\nTranscripts")
    for (name, beam, file_name), text in texts.items():
        print(f"{name:10} beam {beam} {file_name:14} {text}")


if __name__ == "__main__":
    main()
