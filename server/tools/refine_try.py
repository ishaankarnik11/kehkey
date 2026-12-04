"""See what a refinement level types, for texts you choose. Everything stays local.

    python tools/refine_try.py "send it to john comma thanks"
    python tools/refine_try.py --file tests/refine_smart_texts.json
    python tools/refine_try.py --record            your recorded dictations
    python tools/refine_try.py --level light "..."
"""

import argparse
import asyncio
import json
import sys
import time
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from app.config import Settings  # noqa: E402
from app.refine import LEVELS, create_refiner  # noqa: E402
from app.refine.trace import summary  # noqa: E402
from app.textclean import clean_for_typing  # noqa: E402


async def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("texts", nargs="*")
    parser.add_argument("--file", type=Path, help='a JSON list of {"input": ...}')
    parser.add_argument("--record", action="store_true", help="use testdata/refine.jsonl")
    parser.add_argument("--level", choices=LEVELS, default="smart")
    parser.add_argument("--model", default="S1-mini", help="the light level's model")
    args = parser.parse_args()
    settings = Settings().model_copy(
        update={"refine_level": args.level, "refine_model": args.model})
    texts = list(args.texts)
    if args.file:
        texts += [item["input"] for item in json.loads(args.file.read_text(encoding="utf-8"))]
    if args.record:
        lines = settings.refine_record_file.read_text(encoding="utf-8").splitlines()
        texts += list(dict.fromkeys(json.loads(line)["input"] for line in lines if line.strip()))
    if not texts:
        parser.error("give some text, --file or --record")

    refiner = create_refiner(settings)
    await refiner.load()
    print(refiner.describe())
    times = []
    for text in texts:
        started = time.perf_counter()
        result = await refiner.refine(text, lists=True)
        times.append(time.perf_counter() - started)
        print(f"\nHEARD: {text}")
        print(f"TYPED ({times[-1]:.1f} s; {', '.join(result.steps) or 'unchanged'}):")
        print(clean_for_typing(result.text, keep_new_lines=True))
        if result.rejected:
            print(f"  [not used: {'; '.join(result.rejected)}]")
        print("  steps: " + summary(result.trace))
    times.sort()
    print(f"\n{len(texts)} texts, typical {times[len(times) // 2]:.1f} s, slowest {times[-1]:.1f} s")
    await refiner.close()
    return 0


if __name__ == "__main__":
    sys.stdout.reconfigure(errors="replace")
    sys.exit(asyncio.run(main()))
