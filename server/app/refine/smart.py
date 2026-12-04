"""The "smart" level: format and reword according to what was dictated.

    rules ─> classify ─> rewrite ─> code check ─> review ─> layout ─> typed
                                        │        (optional)   ▲  (emails and
                                        └─ refused ──┴─> second   lists only)
                                                         pass

A LangGraph graph with one job per step. "classify" chooses the kind and subject,
which pick the rewrite's instructions. "rewrite" changes words, never layout.
"review", a second model call, compares it with what was said. A refused rewrite
is replaced by the second pass: a different model, the light level's single pass
("S1-mini"), which runs only then. "layout" adds line breaks and list marks to whichever text is used:
code takes only those from the model, so the words stay as they were.
"""

import asyncio
import json
import logging
import time
from dataclasses import replace
from typing import TypedDict

from .base import Refinement, Refiner
from .graph import apply_rules  # also switches LangGraph's online tracing off
from .llm import ModelError
from .rules import Dictionary, protect, remove_fillers, restore
from .smart_checks import apply_layout, check_rewrite, confirmed_mistakes
from .smart_prompts import (
    CHOICE_SCHEMA, CLASSIFY, KINDS, LAYOUT, REVIEW, REVIEW_SCHEMA, SUBJECTS, review_message,
    rewrite_prompt)
from .trace import mark, note, traced

from langgraph.graph import END, START, StateGraph  # noqa: I001

log = logging.getLogger(__name__)

# Shorter texts have nothing to format, and a model has more room to invent.
_MIN_WORDS = 5
# Time given to the light level after the smart one has run out.
_FALLBACK_S = 5.0


class State(TypedDict):
    text: str
    source: str  # as dictated, for the second pass
    lists: bool  # the device can type new lines
    kind: str
    subject: str
    has_list: bool
    candidate: str  # a rewrite that passed the code check
    result: str  # the text to type
    used: str  # where the result came from: "rewrite" or "second pass"
    rejected: tuple[str, ...]
    passed: dict  # outlives a time limit: the best text so far
    trace: list  # the steps that ran


def build_smart_graph(writer, reviewer, light: Refiner):
    """`reviewer` may be None: a rewrite that passes the code check is then used."""

    async def classify(state: State) -> dict:
        note(input=state["text"])
        try:
            choice = json.loads(await writer(CLASSIFY, state["text"], CHOICE_SCHEMA))
            note(model_output=choice)
            kind, subject, has_list = choice["kind"], choice["subject"], choice["has_list"]
            if kind not in KINDS or subject not in SUBJECTS:
                raise ValueError(f"unknown choice {kind}/{subject}")
        except (ModelError, ValueError, KeyError, TypeError) as error:
            # Rewriting as general text is still useful.
            return {"rejected": (*state["rejected"], f"classify: {error}")}
        return {"kind": kind, "subject": subject, "has_list": bool(has_list)}

    async def rewrite(state: State) -> dict:
        guarded, items = protect(state["text"])
        note(input=state["text"], asked_as=f"{state['kind']}/{state['subject']}")
        try:
            reply = restore(
                await writer(rewrite_prompt(state["kind"], state["subject"]), guarded), items)
            note(model_output=reply)
            # "um" and "uh" have one right answer, so code removes any left in.
            edited = "\n".join(remove_fillers(line) for line in reply.split("\n"))
            reason = check_rewrite(state["text"], edited)
        except ModelError as error:
            reason = str(error)
        if reason:
            return {"rejected": (*state["rejected"], f"rewrite: {reason}")}
        state["passed"].update(text=edited, used="rewrite")
        if reviewer is None:
            return {"result": edited, "used": "rewrite"}
        return {"candidate": edited}

    async def review(state: State) -> dict:
        note(input=state["text"], edit=state["candidate"])
        try:
            reply = json.loads(await reviewer(
                REVIEW, review_message(state["text"], state["candidate"]), REVIEW_SCHEMA))
            note(model_output=reply)
            acceptable = reply["acceptable"]
            confirmed = confirmed_mistakes(reply["mistakes"], state["text"], state["candidate"])
            # Claims the model made that the texts did not bear out are left out.
            note(confirmed=confirmed)
            reason = "; ".join(confirmed)[:300]
        except (ModelError, ValueError, KeyError, TypeError) as error:
            # The code check passed, so a failed review does not discard the work.
            return {"result": state["candidate"], "used": "rewrite",
                    "rejected": (*state["rejected"], f"review failed: {error}")}
        if acceptable or not reason:
            return {"result": state["candidate"], "used": "rewrite"}
        state["passed"].clear()
        return {"candidate": "", "rejected": (*state["rejected"], f"review: {reason}")}

    async def second(state: State) -> dict:
        # Without lists: the layout step does that for either text.
        done = await light.refine(state["source"], False)
        state["trace"].extend(done.trace)
        note(output=done.text)
        state["passed"].update(text=done.text, used="second pass")
        return {"result": done.text, "used": "second pass",
                "rejected": (*state["rejected"], *done.rejected)}

    async def layout(state: State) -> dict:
        guarded, items = protect(state["result"])
        note(input=state["result"])
        try:
            laid_out = await writer(LAYOUT, guarded)
            note(model_output=laid_out)
        except ModelError as error:
            return {"rejected": (*state["rejected"], f"layout: {error}")}
        arranged = apply_layout(guarded, laid_out)
        if arranged is None:  # the text is typed without the layout
            return {"rejected": (*state["rejected"], "layout: sent back a different text")}
        return {"result": restore(arranged, items)}

    def finished(state: State) -> str:
        wanted = state["lists"] and (state["has_list"] or state["kind"] in ("email", "list"))
        return "layout" if wanted and state["result"] else END

    def after_rewrite(state: State) -> str:
        if state["result"]:
            return finished(state)
        return "review" if state["candidate"] else "second"

    def after_review(state: State) -> str:
        return finished(state) if state["result"] else "second"

    graph = StateGraph(State)
    for name, node in (("classify", classify), ("rewrite", rewrite), ("review", review),
                       ("second", second), ("layout", layout)):
        graph.add_node(name, traced("smart", name, node))
    graph.add_edge(START, "classify")
    graph.add_edge("classify", "rewrite")
    graph.add_conditional_edges("rewrite", after_rewrite, ["review", "second", "layout", END])
    graph.add_conditional_edges("review", after_review, ["second", "layout", END])
    graph.add_conditional_edges("second", finished, ["layout", END])
    graph.add_edge("layout", END)
    return graph.compile()


class SmartRefiner(Refiner):
    level = "smart"

    def __init__(
        self, writer, light: Refiner, dictionary: Dictionary, time_limit_s: float, reviewer=None,
    ) -> None:
        self._writer = writer
        self._reviewer = reviewer
        self._light = light
        self._dictionary = dictionary
        self._time_limit_s = time_limit_s
        self._graph = build_smart_graph(writer, reviewer, light)

    def _models(self) -> list:
        """Each model once, in order of use."""
        models = [self._writer, self._reviewer]
        return list({id(m): m for m in models if m is not None}.values())

    async def load(self) -> None:
        await self._light.load()
        for model in self._models():
            if load := getattr(model, "load", None):
                await load()

    async def close(self) -> None:
        await self._light.close()
        for model in self._models():
            if close := getattr(model, "close", None):
                await close()

    def describe(self) -> str:
        def name(model) -> str:
            return getattr(model, "model", "model")

        review = f", reviewed by {name(self._reviewer)}" if self._reviewer else ""
        return (f"smart ({name(self._writer)}{review}, through LangGraph), second pass "
                f"{self._light.describe()}")

    async def refine(self, text: str, lists: bool = False) -> Refinement:
        started = time.perf_counter()
        ruled = apply_rules(text, self._dictionary, fillers=False)
        if len(ruled.split()) < _MIN_WORDS:
            short = await self._light.refine(text, lists)
            skipped = mark("smart", "skipped", f"fewer than {_MIN_WORDS} words")
            return replace(short, trace=(*short.trace, skipped))
        passed: dict = {}
        trace: list[dict] = []
        start = {"text": ruled, "source": text, "lists": lists, "kind": "note",
                 "subject": "general", "has_list": False, "candidate": "", "result": "",
                 "used": "", "rejected": (), "passed": passed, "trace": trace}
        left = self._time_limit_s - (time.perf_counter() - started)
        try:
            state = await asyncio.wait_for(self._graph.ainvoke(start), max(left, 0.1))
        except TimeoutError:
            if passed:
                return Refinement(
                    passed["text"], (passed["used"],), ("cut short by the time limit",),
                    tuple(trace))
            return await self._instead(text, "time limit reached", trace)
        except Exception:
            log.exception("Smart refinement failed")
            return await self._instead(text, "refinement failed", trace)
        if not state["result"]:
            return await self._instead(text, "nothing to type", trace)
        if state["used"] == "second pass" and any(
                reason.startswith("layout:") for reason in state["rejected"]):
            # The formatter's work was refused: the light model can do lists itself.
            listed = await self._light.refine(text, True)
            steps = (f"{state['kind']}/{state['subject']}", "second pass")
            return Refinement(
                listed.text, steps, (*state["rejected"], *listed.rejected),
                (*trace, *listed.trace))
        laid_out = ("layout",) if "\n" in state["result"] else ()
        steps = (f"{state['kind']}/{state['subject']}", state["used"], *laid_out)
        return Refinement(state["result"], steps, state["rejected"], tuple(trace))

    async def _instead(self, text: str, reason: str, trace: list) -> Refinement:
        """The light level's result, when the graph gave nothing."""
        try:
            # Briefly: the device is waiting, and the model may be what stalled.
            light = await asyncio.wait_for(self._light.refine(text, False), _FALLBACK_S)
        except TimeoutError:
            plain = apply_rules(text, self._dictionary)
            return Refinement(plain, ("rules",), (reason, "light pass too slow"), tuple(trace))
        return Refinement(
            light.text, light.steps, (reason, *light.rejected), (*trace, *light.trace))
