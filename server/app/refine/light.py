"""The "light" level: addresses, fillers, repeats, corrections and spoken
punctuation, keeping the speaker's wording."""

import asyncio
import logging

from .base import Refinement, Refiner
from .graph import apply_rules, build_graph, build_normaliser_graph
from .rules import Dictionary
from .s1mini import DISPLAY_NAME
from .trace import mark

log = logging.getLogger(__name__)


class LightRefiner(Refiner):
    level = "light"
    _build = staticmethod(build_graph)

    def __init__(self, model, dictionary: Dictionary, time_limit_s: float) -> None:
        self._model = model
        self._dictionary = dictionary
        self._time_limit_s = time_limit_s
        self._graph = self._build(model, dictionary)

    async def load(self) -> None:
        if load := getattr(self._model, "load", None):
            await load()

    async def close(self) -> None:
        if close := getattr(self._model, "close", None):
            await close()

    def _model_name(self) -> str:
        return getattr(self._model, "model", "model")

    def describe(self) -> str:
        return f"{self.level} ({self._model_name()}, through LangGraph)"

    async def refine(self, text: str, lists: bool = False) -> Refinement:
        trace: list[dict] = []
        start = {"text": text, "lists": lists, "steps": (), "rejected": (), "trace": trace}
        try:
            result = await asyncio.wait_for(self._graph.ainvoke(start), self._time_limit_s)
        except TimeoutError:
            return self._rules_only(text, "time limit reached", trace)
        except Exception:
            log.exception("Refinement failed")
            return self._rules_only(text, "refinement failed", trace)
        return Refinement(result["text"], result["steps"], result["rejected"], tuple(trace))

    def _rules_only(self, text: str, reason: str, trace: list) -> Refinement:
        """The code rules are instant and safe, so they still apply."""
        try:
            changed = apply_rules(text, self._dictionary)
        except Exception:
            log.exception("The rules failed")
            changed = text
        steps = ("rules",) if changed != text else ()
        fallback = mark("light", "fallback", f"refused: {reason}")
        return Refinement(changed, steps, (reason,), (*trace, fallback))


class S1Refiner(LightRefiner):
    """The same level, done by "S1-mini" in one pass."""

    _build = staticmethod(build_normaliser_graph)

    def _model_name(self) -> str:
        return DISPLAY_NAME
