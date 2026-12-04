"""Score the refiner against examples, with the real local models.

    python tools/refine_eval.py                          code rules, then qwen3:8b
    python tools/refine_eval.py --models qwen3:8b qwen3:14b S1-mini
    python tools/refine_eval.py --file my_examples.json  your own examples
    python tools/refine_eval.py --text "um send it"      one text, step by step

An example is {"kind", "input", "expected", "also": [other accepted outputs]}.
Compare ignoring capital letters and spacing, but not punctuation.
"""

import argparse
import asyncio
import json
import sys
import time
from collections import defaultdict
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from app.config import Settings  # noqa: E402
from app.refine import Refiner, create_refiner  # noqa: E402
from app.refine.graph import apply_rules  # noqa: E402
from app.refine.rules import Dictionary  # noqa: E402
from app.textclean import clean_for_typing  # noqa: E402


def same(output: str, example: dict) -> bool:
    def plain(text: str) -> str:
        return " ".join(text.lower().split())

    return plain(output) in {plain(t) for t in [example["expected"], *example.get("also", [])]}


def report(name: str, results: list, show_all: bool) -> None:
    right = [r for r in results if r["right"]]
    # "Damaged": changed into something that is neither the input nor wanted.
    damaged = [r for r in results if not r["right"] and r["output"] != r["example"]["input"]]
    missed = len(results) - len(right) - len(damaged)
    times = sorted(r["seconds"] for r in results)
    print(f"\n===== {name}")
    print(f"correct {len(right)}/{len(results)}   left unfixed {missed}   WRONGLY CHANGED {len(damaged)}")
    print(f"time per text: typical {times[len(times) // 2]:.2f} s, slowest {times[-1]:.2f} s")
    kinds = defaultdict(list)
    for r in results:
        kinds[r["example"]["kind"]].append(r["right"])
    print("by kind: " + ", ".join(f"{k} {sum(v)}/{len(v)}" for k, v in kinds.items()))
    for r in results:
        if r["right"] and not show_all:
            continue
        mark = "ok     " if r["right"] else ("CHANGED" if r in damaged else "missed ")
        print(f"  {mark} in : {r['example']['input']}")
        if r["output"] != r["example"]["input"]:
            print(f"          out: {r['output']}")
        if r["rejected"]:
            print(f"          refused: {'; '.join(r['rejected'])}")


def build(settings: Settings, model: str, private_dictionary: bool) -> Refiner:
    update = {"refine_level": "light", "refine_model": model, "refine_timeout_s": 60.0}
    if not private_dictionary:  # scores must not depend on private phrases
        update["refine_dictionary"] = Path("no-dictionary")
    return create_refiner(settings.model_copy(update=update))


async def main() -> int:
    parser = argparse.ArgumentParser()
    server = Path(__file__).resolve().parent.parent
    parser.add_argument("--file", type=Path, default=server / "tests" / "refine_examples.json")
    parser.add_argument("--models", nargs="+", default=["qwen3:8b"])
    parser.add_argument("--text", help="refine one text instead of scoring")
    parser.add_argument("--all", action="store_true", help="show correct results too")
    args = parser.parse_args()
    settings = Settings()

    if args.text:
        for name in args.models:
            refiner = build(settings, name, private_dictionary=True)
            result = await refiner.refine(args.text)
            print(f"{name}: {clean_for_typing(result.text)}")
            print(f"  steps: {', '.join(result.steps) or 'none'}")
            if result.rejected:
                print(f"  refused: {'; '.join(result.rejected)}")
            await refiner.close()
        return 0

    examples = json.loads(args.file.read_text(encoding="utf-8"))
    rules_only = []
    for example in examples:
        started = time.perf_counter()
        output = clean_for_typing(apply_rules(example["input"], Dictionary()))
        rules_only.append({"example": example, "output": output, "right": same(output, example),
                           "seconds": time.perf_counter() - started, "rejected": ()})
    report("code rules only (no model)", rules_only, False)

    for name in args.models:
        refiner = build(settings, name, private_dictionary=False)
        await refiner.load()
        results = []
        for example in examples:
            started = time.perf_counter()
            result = await refiner.refine(example["input"])
            output = clean_for_typing(result.text)
            results.append({"example": example, "output": output, "right": same(output, example),
                            "seconds": time.perf_counter() - started, "rejected": result.rejected})
        report(f"LangGraph light level with {name}", results, args.all)
        await refiner.close()
    return 0


if __name__ == "__main__":
    sys.exit(asyncio.run(main()))
