"""Which graph steps ran for a dictation, how long each took and what it decided.

Every Refinement carries this trail. The server logs it as one line and, unless
APP_REFINE_TRACE=false, adds it to testdata/graph.jsonl. With
APP_REFINE_RECORD=true each step's input and output are kept too, to improve its
prompt from. tools/graph_report.py reads the file.

A step is a dict: graph, node, seconds, outcome and, optionally, detail.
"""

import asyncio
import json
import logging
import re
import time
from collections.abc import Awaitable, Callable, Iterable
from contextvars import ContextVar
from pathlib import Path

log = logging.getLogger(__name__)

_current: ContextVar[dict | None] = ContextVar("refine_step", default=None)


def note(**details) -> None:
    """From inside a step: keep what it was given or made."""
    step = _current.get()
    if step is not None:
        step.setdefault("detail", {}).update(details)


def mark(graph: str, node: str, outcome: str) -> dict:
    """A step that is not a graph node, such as a skip or a fallback."""
    return {"graph": graph, "node": node, "seconds": 0.0, "outcome": outcome}


def traced(graph: str, name: str, node: Callable[[dict], Awaitable[dict]]):
    """The graph node, adding itself to state["trace"] each time it runs."""

    async def run(state):
        # Added before it runs, so a step stopped by the time limit still shows.
        step = {"graph": graph, "node": name, "seconds": None, "outcome": "cut short"}
        state["trace"].append(step)
        token = _current.set(step)
        started = time.perf_counter()
        try:
            update = await node(state)
        except asyncio.CancelledError:
            raise
        except Exception as error:
            step["outcome"] = f"error: {type(error).__name__}"
            raise
        finally:
            step["seconds"] = round(time.perf_counter() - started, 3)
            _current.reset(token)
        step["outcome"] = _outcome(name, state, update)
        return update

    # LangGraph reads the parameter's type to know what to pass.
    run.__annotations__ = getattr(node, "__annotations__", {})
    return run


def _outcome(name: str, state: dict, update: dict) -> str:
    if name == "classify" and "kind" in update:
        return f"{update['kind']}/{update['subject']}" + (", list" if update["has_list"] else "")
    new = tuple(update.get("rejected", ()))[len(state.get("rejected", ())):]
    changed = any(
        update.get(key) and update[key] != state.get(key)
        for key in ("text", "candidate", "result"))
    if new:
        return f"{'partly' if changed else 'refused'}: {'; '.join(new)}"
    if name == "review":
        return "accepted"
    return "done" if changed else "no change"


def without_words(steps: Iterable[dict]) -> list[dict]:
    """The steps with no dictated words: no detail, and reasons cut before any
    quoted or bracketed text."""
    return [
        {**{k: v for k, v in step.items() if k != "detail"},
         "outcome": re.split(r"['\"(]", step["outcome"], maxsplit=1)[0].rstrip(" :")}
        for step in steps
    ]


def summary(steps: Iterable[dict]) -> str:
    """One line: "light: rules done 0.00s > normalise done 0.31s | smart: ..." """
    parts: list[str] = []
    graph = None
    for step in steps:
        seconds = "?" if step["seconds"] is None else f"{step['seconds']:.2f}s"
        outcome = step["outcome"] if len(step["outcome"]) <= 90 else step["outcome"][:87] + "..."
        text = f"{step['node']} [{outcome}] {seconds}"
        if step["graph"] == graph:
            parts.append(f" > {text}")
        else:
            parts.append(f"{' | ' if parts else ''}{step['graph']}: {text}")
            graph = step["graph"]
    return "".join(parts)


def append(path: Path, record: dict) -> None:
    try:
        path.parent.mkdir(parents=True, exist_ok=True)
        with path.open("a", encoding="utf-8") as file:
            file.write(json.dumps(record, ensure_ascii=False) + "\n")
    except OSError as error:
        log.warning("Could not write the step log: %s", error)


def route_problems(record: dict) -> list[str]:
    """Why the steps that ran are not the ones that should have, if so.

    Restates the routing rules in smart.py and graph.py from what each step
    reported, so a wrong turn shows up.
    """
    level = record["level"]
    ran = {graph: [s for s in record["nodes"] if s["graph"] == graph] for graph in ("light", "smart")}
    problems = []
    if ran["light"] and ran["light"][0]["node"] not in ("rules", "fallback"):
        problems.append(f"the light steps began with {ran['light'][0]['node']}")
    if level != "smart":
        if not ran["light"]:
            problems.append("the light steps did not run")
        if ran["smart"]:
            problems.append(f"smart steps ran at level {level}")
        return problems

    nodes = [s["node"] for s in ran["smart"]]
    cut_short = any(s["outcome"] == "cut short" or s["outcome"].startswith("error")
                    for s in ran["smart"])
    # The light level runs only as the second pass, or for a short or stalled text.
    if nodes == ["skipped"] or "second" in nodes:
        if not ran["light"] and not cut_short:
            problems.append("the light steps did not run")
    elif ran["light"] and not cut_short:
        problems.append("the light steps ran though nothing needed them")
    if nodes == ["skipped"]:
        return problems
    outcomes = {s["node"]: s["outcome"] for s in ran["smart"]}

    def refused(node: str) -> bool:
        return outcomes.get(node, "").startswith("refused")

    expected = ["classify", "rewrite"]
    if refused("rewrite"):
        expected.append("second")
    elif record["review"]:
        expected.append("review")
        if refused("review"):
            expected.append("second")
    chosen = re.match(r"(\w+)/\w+(, list)?$", outcomes.get("classify", ""))
    kind, has_list = (chosen[1], bool(chosen[2])) if chosen else ("note", False)
    if record["lists"] and (has_list or kind in ("email", "list")):
        expected.append("layout")
    if nodes != (expected[: len(nodes)] if cut_short else expected):
        problems.append(f"ran {' > '.join(nodes)}; expected {' > '.join(expected)}")
    return problems
