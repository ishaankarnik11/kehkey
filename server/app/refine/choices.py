"""The cleanup levels the server offers. A device picks one by name."""

import asyncio
import logging
from collections.abc import Sequence

from ..config import Settings
from .base import Refiner

log = logging.getLogger(__name__)


class Refiners:
    """The default level and every other one a device may choose."""

    def __init__(self, default: Refiner, offered: Sequence[Refiner] = ()) -> None:
        self.default = default
        self._offered = {refiner.level: refiner for refiner in offered}
        self._offered[default.level] = default
        self._warming: dict[str, asyncio.Task] = {}

    def offered(self) -> list[Refiner]:
        return list(self._offered.values())

    def levels(self) -> list[str]:
        return list(self._offered)

    def get(self, level: str | None) -> Refiner | None:
        """The named level, the default for no name, or None if not offered."""
        return self._offered.get(level) if level else self.default

    async def load(self) -> None:
        # Only the default: other levels take graphics memory when first chosen.
        await self.default.load()

    def warm(self, refiner: Refiner) -> None:
        """Load a level's models in the background.

        Called when a dictation starts, so the models load while the speaker
        talks and not after they stop. Quick if they are already loaded.
        """
        running = self._warming.get(refiner.level)
        if running and not running.done():
            return

        async def load() -> None:
            try:
                await refiner.load()
            except Exception:
                log.exception("Could not load the %s level", refiner.level)

        self._warming[refiner.level] = asyncio.create_task(load())

    async def close(self) -> None:
        for task in self._warming.values():
            task.cancel()
        await asyncio.gather(*self._warming.values(), return_exceptions=True)
        for refiner in self.offered():
            await refiner.close()


def create_refiners(settings: Settings) -> Refiners:
    """The default (APP_REFINE_LEVEL) plus those of APP_REFINE_CHOICES."""
    from . import LEVELS, create_refiner

    names = [name.strip() for name in settings.refine_choices.split(",") if name.strip()]
    unknown = [name for name in names if name not in LEVELS]
    if unknown:
        raise ValueError(
            f"APP_REFINE_CHOICES has unknown level(s) {', '.join(unknown)}. "
            f"Known: {', '.join(LEVELS)}")
    default = create_refiner(settings)
    offered = []
    for name in dict.fromkeys([*names, settings.refine_level]):
        if name == settings.refine_level:
            offered.append(default)
            continue
        try:
            offered.append(create_refiner(settings.model_copy(update={"refine_level": name})))
        except (ImportError, ValueError) as error:
            log.warning("Cleanup level %s is not offered: %s", name, error)
    return Refiners(default, offered)
