"""Read the step log: which graph steps ran, how long they took, what they decided.

    python tools/graph_report.py                  the whole log, summed up
    python tools/graph_report.py --runs 10        the last 10 dictations, step by step
    python tools/graph_report.py --node classify  what that step was given and made
    python tools/graph_report.py --since 2026-11-29T19:00

Inputs and outputs are only there for dictations made with APP_REFINE_RECORD=true.
"""

import argparse
import json
import sys
from collections import Counter, defaultdict
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from app.config import Settings  # noqa: E402
from app.refine.trace import route_problems, summary, without_words  # noqa: E402


def read(path: Path) -> list[dict]:
    records = []
    for line in path.read_text(encoding="utf-8").splitlines():
        try:
            records.append(json.loads(line))
        except ValueError:
            print("(skipped an unreadable line)")
    return records


def overview(records: list[dict]) -> None:
    print(f"{len(records)} dictations, {records[0]['time']} to {records[-1]['time']}")
    print("levels: " + ", ".join(f"{k} {v}" for k, v in Counter(r["level"] for r in records).items()))
    times = sorted(r["seconds"] for r in records)
    print(f"time per dictation: typical {times[len(times) // 2]:.2f} s, slowest {times[-1]:.2f} s")

    steps = defaultdict(list)
    for record in records:
        for step in record["nodes"]:
            steps[(step["graph"], step["node"])].append(step)
    # "unused": ran and changed nothing, so its time bought nothing.
    print(f"\n{'step':18}{'runs':>5}{'typical':>9}{'slowest':>9}{'total':>9}{'refused':>9}"
          f"{'unused':>8}{'cut':>5}")
    for (graph, node), found in sorted(steps.items()):
        seconds = sorted(s["seconds"] for s in found if s["seconds"] is not None) or [0.0]
        refused = sum(s["outcome"].startswith(("refused", "partly", "error")) for s in found)
        unused = sum(s["outcome"] == "no change" for s in found)
        cut = sum(s["outcome"] == "cut short" for s in found)
        print(f"{graph + ' ' + node:18}{len(found):>5}{seconds[len(seconds) // 2]:>8.2f}s"
              f"{seconds[-1]:>8.2f}s{sum(seconds):>8.1f}s{refused:>9}{unused:>8}{cut:>5}")

    chosen = Counter(s["outcome"] for s in steps.get(("smart", "classify"), []))
    if chosen:
        print("\nclassified as: " + ", ".join(f"{k} ({v})" for k, v in chosen.most_common()))
    paths = Counter(
        " > ".join(s["node"] for s in r["nodes"] if s["graph"] == r["level"]) or "(none)"
        for r in records if r["level"] != "off")
    print("\npaths taken:")
    for path, count in paths.most_common():
        print(f"  {count:>3}  {path}")
    # Why work was thrown away, without the quoted words, so alike reasons group.
    reasons = Counter(
        (step["node"], without_words([step])[0]["outcome"]
         .removeprefix("refused: ").removeprefix("partly: ").removeprefix(f"{step['node']}: "))
        for r in records for step in r["nodes"]
        if step["outcome"].startswith(("refused", "partly", "error")))
    if reasons:
        print("\nwhy steps were refused:")
        for (node, reason), count in reasons.most_common(12):
            print(f"  {count:>3}  {node}: {reason}")
    wrong = [(r, p) for r in records if r["level"] != "off" for p in route_problems(r)]
    print(f"\nwrong routes: {len(wrong) or 'none'}")
    for record, problem in wrong[-10:]:
        print(f"  {record['time']} {record['level']}: {problem}")


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--file", type=Path, default=Settings().refine_trace_file)
    parser.add_argument("--runs", type=int, help="show the last N dictations step by step")
    parser.add_argument("--node", help="show one step's inputs and outputs")
    parser.add_argument("--last", type=int, default=10, help="how many to show with --node")
    parser.add_argument("--since", help="only dictations from this time on")
    args = parser.parse_args()
    if not args.file.is_file():
        print(f"No step log yet: {args.file}")
        return 1
    records = [r for r in read(args.file) if not args.since or r["time"] >= args.since]
    if not records:
        print("No dictations to show.")
        return 1

    if args.node:
        found = [(r, s) for r in records for s in r["nodes"] if s["node"] == args.node]
        for record, step in found[-args.last:]:
            print(f"\n{record['time']}  {step['graph']} {step['node']}  "
                  f"{step['seconds']} s  [{step['outcome']}]")
            for name, value in step.get("detail", {}).items():
                print(f"  {name}: {json.dumps(value, ensure_ascii=False)}")
            if "detail" not in step:
                print("  (no text kept: recording was off)")
        print(f"\n{len(found)} run(s) of {args.node}")
    elif args.runs:
        for record in records[-args.runs:]:
            sizes = record["characters"]
            print(f"\n{record['time']}  {record['level']}  {record['seconds']:.2f} s  "
                  f"{sizes[0]} -> {sizes[1]} characters")
            print("  " + summary(record["nodes"]).replace(" | ", "\n  "))
            for problem in route_problems(record):
                print(f"  WRONG ROUTE: {problem}")
    else:
        overview(records)
    return 0


if __name__ == "__main__":
    sys.stdout.reconfigure(errors="replace")
    sys.exit(main())
