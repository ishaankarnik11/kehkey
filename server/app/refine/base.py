"""The one interface a text refiner implements.

A refiner turns a transcript into what the speaker meant to type. It is used on
dictation only, on the whole text. It must never lose text: when unsure, it
gives back what it was given.
"""

from abc import ABC, abstractmethod
from dataclasses import dataclass


@dataclass(frozen=True)
class Refinement:
    text: str
    steps: tuple[str, ...] = ()  # steps that changed the text
    rejected: tuple[str, ...] = ()  # steps whose result was not used, and why
    trace: tuple[dict, ...] = ()  # every step that ran, in order (see trace.py)


class Refiner(ABC):
    level: str

    async def load(self) -> None:
        """Prepare at server start."""

    async def close(self) -> None:
        """Release connections at server stop."""

    def describe(self) -> str:
        return self.level

    @abstractmethod
    async def refine(self, text: str, lists: bool = False) -> Refinement:
        """Refine one dictated text. Must not raise for a model failure.

        `lists` allows list items on lines of their own, for a device that can
        type new lines. A refiner may ignore it.
        """


class NoRefiner(Refiner):
    level = "off"

    async def refine(self, text: str, lists: bool = False) -> Refinement:
        return Refinement(text)
