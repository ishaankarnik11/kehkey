"""Runs a prompt on a local model through Ollama. The text stays on this computer."""

import logging
import re
import time
from collections.abc import Callable

import httpx

from .prompts import Prompt

log = logging.getLogger(__name__)

_KEEP_LOADED = "30m"


def _tagged(text: str) -> str:
    """Mark the text as dictation, unless the caller has marked it already."""
    return text if text.startswith("<dictation>") else f"<dictation>{text}</dictation>"


class ModelError(Exception):
    """The model could not be asked, or gave no usable reply."""


class OllamaModel:
    def __init__(
        self,
        model: str,
        url: str,
        timeout_s: float,
        transport: httpx.AsyncBaseTransport | None = None,
    ) -> None:
        self.model = model
        self._used = False  # whether Ollama may be holding the model for us
        self._client = httpx.AsyncClient(base_url=url, timeout=timeout_s, transport=transport)

    async def load(self) -> None:
        """Load the model now, so the first dictation does not wait for it."""
        started = time.perf_counter()
        self._used = True
        try:
            response = await self._client.post(
                "/api/generate",
                json={"model": self.model, "keep_alive": _KEEP_LOADED, "options": {"num_ctx": 4096}},
                timeout=120,
            )
            response.raise_for_status()
        except httpx.HTTPError as error:
            # The server still runs; text is then typed with only the code rules.
            log.warning("Cannot load %s. Is Ollama running? (%s)", self.model, error)
            return
        log.info("Loaded %s in %.1f s", self.model, time.perf_counter() - started)

    async def close(self) -> None:
        # Unload the model, which frees its graphics memory. Not one we never used:
        # asking would load it first.
        if self._used:
            try:
                await self._client.post(
                    "/api/generate", json={"model": self.model, "keep_alive": 0}, timeout=5)
            except httpx.HTTPError:
                pass
        await self._client.aclose()

    async def __call__(self, prompt: Prompt, text: str, schema: dict | None = None) -> str:
        """The model's reply for `text`; with `schema`, JSON of that shape."""
        messages = [{"role": "system", "content": prompt.instructions}]
        for dictated, edited in prompt.examples:
            messages.append({"role": "user", "content": _tagged(dictated)})
            messages.append({"role": "assistant", "content": edited})
        messages.append({"role": "user", "content": _tagged(text)})
        content = await self._request(
            "/api/chat",
            {"messages": messages, "think": False, **({"format": schema} if schema else {})},
            text,
            lambda reply: reply["message"]["content"],
        )
        return re.sub(r"</?(?:dictation|edit)>", "", content).strip()

    async def _request(
        self, path: str, body: dict, text: str, read: Callable[[dict], str]
    ) -> str:
        self._used = True
        try:
            response = await self._client.post(
                path,
                json={
                    "model": self.model,
                    "stream": False,
                    "keep_alive": _KEEP_LOADED,
                    # The edit is never much longer than the text, which stops a
                    # model that starts writing something of its own.
                    "options": {"temperature": 0, "num_ctx": 4096, "num_predict": len(text) // 2 + 80},
                    **body,
                },
            )
            response.raise_for_status()
            reply = response.json()
            content = read(reply).strip()
        except (httpx.HTTPError, ValueError, KeyError, TypeError, AttributeError) as error:
            raise ModelError(f"{type(error).__name__}: {error}") from error
        if reply.get("done_reason") == "length":
            raise ModelError("the reply was cut off")
        return content
