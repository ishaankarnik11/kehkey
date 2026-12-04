""""S1-mini" by "Superwhisper": a small model that only cleans up transcripts.

It takes no instructions: a fixed system prompt, a control line, then the text.
Added to Ollama by tools/setup_s1_mini.py.
"""

import re

import httpx

from ..textclean import split_for_typing
from .llm import OllamaModel

OLLAMA_NAME = "S1-mini"
DISPLAY_NAME = '"S1-mini" by "Superwhisper"'  # the licence asks for this exact name
STYLINGS = ("casual", "semi-casual", "semi-formal", "formal")
# The model was trained on this wording; changing it can garble the output.
SYSTEM_PROMPT = (
    "You are a text normalizer for speech-to-text transcripts. The input begins with a "
    "control line specifying the styling, structure, and context settings; clean the "
    "transcript to match those settings and output only the cleaned text."
)
# The exact text the model expects, ending in an empty "thinking" block. It is
# sent "raw": through an Ollama template (0.40.19) the end of it is lost and the
# model returns nothing usable.
PROMPT = (
    "<|im_start|>system\n{system}<|im_end|>\n"
    "<|im_start|>user\n{control}\n{text}<|im_end|>\n"
    "<|im_start|>assistant\n<think>\n\n</think>\n\n"
)
# A few sentences at a time: a refused piece then costs little, and it is far
# below the model's advised limit of about 1,000 tokens.
PIECE_CHARS = 600


def is_s1_mini(name: str) -> bool:
    return name.split(":")[0].lower() == OLLAMA_NAME.lower()


def pieces(text: str, limit: int = PIECE_CHARS) -> list[str]:
    """Cut long text at sentence ends, or between words if a sentence is long."""
    result: list[str] = []
    for sentence in re.split(r"(?<=[.!?])\s+", text.strip()):
        for part in split_for_typing(sentence, limit):
            if result and len(result[-1]) + 1 + len(part) <= limit:
                result[-1] += " " + part
            else:
                result.append(part)
    return result


class S1Mini(OllamaModel):
    def __init__(
        self,
        url: str,
        timeout_s: float,
        styling: str = "semi-formal",
        transport: httpx.AsyncBaseTransport | None = None,
        model: str = OLLAMA_NAME,
    ) -> None:
        super().__init__(model, url, timeout_s, transport)
        self._styling = styling

    async def normalise(self, text: str, lists: bool = False) -> str:
        # "lists" puts items on new lines, so only for a device that can type them.
        structure = "lists" if lists else "prose"
        control = f"[Styling: {self._styling}] [Structure: {structure}] [Context: general]"
        # Dictated text must not be able to end its part of the prompt.
        text = text.replace("<|", "<").replace("|>", ">")
        prompt = PROMPT.format(system=SYSTEM_PROMPT, control=control, text=text)
        return await self._request(
            "/api/generate",
            {"prompt": prompt, "raw": True},
            text,
            lambda reply: reply["response"],
        )
