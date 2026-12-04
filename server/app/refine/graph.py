"""The clean-up steps as LangGraph graphs.

A general model (qwen3), given one prompted job at a time:

    rules ─> corrections ─> punctuation
      │            └──────────────┴────> end
      └─ a step runs only if the text shows a need for it

A transcript normaliser ("S1-mini"):

    rules (dictionary and addresses) ─> normalise

Code chooses the steps and judges each model edit. A refused edit leaves the text
as it was before that step.
"""

import os
import re
from collections.abc import Awaitable, Callable
from typing import TypedDict

# Dictated text must stay on this computer: switch off LangSmith tracing, even if
# the environment asks for it. Set before the library is imported.
os.environ["LANGSMITH_TRACING"] = "false"
os.environ["LANGCHAIN_TRACING_V2"] = "false"

from langgraph.graph import END, START, StateGraph  # noqa: E402

from .checks import check_corrections, check_normalised, check_punctuation  # noqa: E402
from .llm import ModelError  # noqa: E402
from .prompts import CORRECTIONS, PUNCTUATION, Prompt  # noqa: E402
from .rules import Dictionary, addresses, protect, remove_fillers, restore  # noqa: E402
from .s1mini import pieces  # noqa: E402
from .trace import note, traced  # noqa: E402

Model = Callable[[Prompt, str], Awaitable[str]]

# Signs that something may need deleting. Many are ordinary words, so they only
# decide whether the model is asked; it and the checks decide the rest.
_MAY_NEED_CORRECTIONS = re.compile(
    r"\b(?:no|sorry|actually|i mean|you know|scratch that|make that|wait|rather|correction)\b"
    r"|\b(\w+)[\s,]+\1\b"  # a repeated word
    r"|\b(\w+ \w+)[\s,.]+\2\b",  # a repeated pair of words
    re.IGNORECASE,
)
_MAY_NEED_PUNCTUATION = re.compile(
    r"\b(?:comma|full stop|period|question mark|exclamation (?:mark|point)|colon|semicolon)\b",
    re.IGNORECASE,
)


_LIST_ITEM = re.compile(r"\s*(?:[-*]|\d+[.)])\s")


class State(TypedDict):
    text: str
    lists: bool  # list items may go on lines of their own ("S1-mini" only)
    steps: tuple[str, ...]
    rejected: tuple[str, ...]
    trace: list  # the steps that ran


def apply_rules(text: str, dictionary: Dictionary, fillers: bool = True) -> str:
    text = dictionary.apply(text)
    return addresses(remove_fillers(text) if fillers else text)


def _rules_node(dictionary: Dictionary, fillers: bool = True):
    async def rules(state: State) -> dict:
        text = apply_rules(state["text"], dictionary, fillers)
        note(input=state["text"], output=text)
        steps = ("rules",) if text != state["text"] else ()
        return {"text": text, "steps": steps}

    return rules


def build_normaliser_graph(model, dictionary: Dictionary):
    """For a model made only to clean up transcripts ("S1-mini"): it does every
    job in one pass, so there is one model step."""

    async def normalise(state: State) -> dict:
        parts, rejected, steps = [], list(state["rejected"]), list(state["steps"])
        used = plain = False
        made: list[str] = []
        # Long text goes a piece at a time. A refused piece keeps its words, less
        # the "um"s.
        for piece in pieces(state["text"]):
            try:
                edited = await model.normalise(piece, state["lists"])
                made.append(edited)
                reason = check_normalised(piece, edited)
            except ModelError as error:
                reason = str(error)
            if reason:
                rejected.append(f"normalise: {reason}")
                parts.append(remove_fillers(piece))
                plain = plain or parts[-1] != piece
            else:
                parts.append(edited)
                used = used or edited != piece
        if plain and "rules" not in steps:
            steps.append("rules")
        if used:
            steps.append("normalise")
        note(input=state["text"], model_output=made)
        text = ""
        for part in filter(None, parts):
            # Text after a list starts on a new line, not after its last item.
            after_list = _LIST_ITEM.match(text.rpartition("\n")[2])
            text += ("\n" if after_list else " " if text else "") + part
        return {"text": text, "steps": tuple(steps), "rejected": tuple(rejected)}

    graph = StateGraph(State)
    # The "um" rule is left out: the model removes them itself, and tidies the
    # commas better.
    graph.add_node("rules", traced("light", "rules", _rules_node(dictionary, fillers=False)))
    graph.add_node("normalise", traced("light", "normalise", normalise))
    graph.add_edge(START, "rules")
    graph.add_conditional_edges(
        "rules", lambda state: "normalise" if state["text"].strip() else END, ["normalise", END])
    graph.add_edge("normalise", END)
    return graph.compile()


def build_graph(model: Model, dictionary: Dictionary):
    def model_step(name: str, prompt: Prompt, check):
        async def run(state: State) -> dict:
            guarded, items = protect(state["text"])
            try:
                edited = await model(prompt, guarded)
            except ModelError as error:
                return {"rejected": (*state["rejected"], f"{name}: {error}")}
            note(input=guarded, model_output=edited)
            if reason := check(guarded, edited):
                return {"rejected": (*state["rejected"], f"{name}: {reason}")}
            text = restore(edited, items)
            changed = (name,) if text != state["text"] else ()
            return {"text": text, "steps": (*state["steps"], *changed)}

        return run

    def after_rules(state: State) -> str:
        if _MAY_NEED_CORRECTIONS.search(state["text"]):
            return "corrections"
        return after_corrections(state)

    def after_corrections(state: State) -> str:
        return "punctuation" if _MAY_NEED_PUNCTUATION.search(state["text"]) else END

    graph = StateGraph(State)
    graph.add_node("rules", traced("light", "rules", _rules_node(dictionary)))
    for name, prompt, check in (("corrections", CORRECTIONS, check_corrections),
                                ("punctuation", PUNCTUATION, check_punctuation)):
        graph.add_node(name, traced("light", name, model_step(name, prompt, check)))
    graph.add_edge(START, "rules")
    graph.add_conditional_edges("rules", after_rules, ["corrections", "punctuation", END])
    graph.add_conditional_edges("corrections", after_corrections, ["punctuation", END])
    graph.add_edge("punctuation", END)
    return graph.compile()
