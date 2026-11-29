"""The speech-to-text services the server offers. A device picks one by name."""

import logging
from collections.abc import Sequence

from ..config import Settings
from .base import STTProvider
from .factory import PROVIDERS, create_provider

log = logging.getLogger(__name__)


class Providers:
    """The default provider and every other one a device may choose."""

    def __init__(self, default: STTProvider, offered: Sequence[STTProvider] = ()) -> None:
        self.default = default
        self._offered = {provider.name: provider for provider in (offered or (default,))}
        self._offered.setdefault(default.name, default)

    def offered(self) -> list[STTProvider]:
        return list(self._offered.values())

    def get(self, name: str | None) -> STTProvider | None:
        """The named provider, the default for no name, or None if not offered."""
        return self._offered.get(name) if name else self.default

    async def load(self) -> None:
        # Without the default the server is no use, so its failure stops the start.
        await self.default.load()
        for provider in self.offered():
            if provider is self.default:
                continue
            try:
                await provider.load()
            except Exception:
                log.exception("%s did not start and is not offered", provider.name)
                del self._offered[provider.name]

    async def close(self) -> None:
        for provider in self.offered():
            await provider.close()


def create_providers(settings: Settings) -> Providers:
    """The default (APP_STT_PROVIDER) plus those of APP_STT_CHOICES that can run."""
    names = [name.strip() for name in settings.stt_choices.split(",") if name.strip()]
    unknown = [name for name in names if name not in PROVIDERS]
    if unknown:
        raise ValueError(
            f"APP_STT_CHOICES has unknown provider(s) {', '.join(unknown)}. "
            f"Known: {', '.join(sorted(PROVIDERS))}"
        )
    default = create_provider(settings)
    offered = []
    for name in dict.fromkeys([*names, settings.stt_provider]):
        if name == settings.stt_provider:
            offered.append(default)
            continue
        try:
            offered.append(create_provider(settings.model_copy(update={"stt_provider": name})))
        except ValueError as error:
            log.warning("%s is not offered: %s", name, error)
    return Providers(default, offered)
