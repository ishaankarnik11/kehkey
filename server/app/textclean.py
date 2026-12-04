"""Reduce transcripts to characters a US-layout keyboard can type.

Applied to every provider's output, so the device never has to care which
speech-to-text service produced the text.
"""

import re
import unicodedata

_REPLACEMENTS = str.maketrans(
    {
        "‘": "'",
        "’": "'",
        "‚": "'",
        "′": "'",
        "“": '"',
        "”": '"',
        "„": '"',
        "″": '"',
        "‐": "-",
        "‑": "-",
        "‒": "-",
        "–": "-",
        "—": "-",
        "−": "-",
        "…": "...",
        "×": "x",
        # Without these, money would silently lose its currency.
        "₹": "Rs ",
        "€": "EUR ",
        "£": "GBP ",
        "°": " degrees ",
    }
)


def clean_for_typing(text: str, keep_new_lines: bool = False) -> str:
    """Return printable ASCII with single spaces and, normally, no line breaks.

    Line breaks are removed on purpose: typing Enter could send a message or
    run a command on the paired device. They are kept only for a device that
    asked for them (it types Shift+Enter), with at most one empty line together.
    """
    if keep_new_lines:
        lines = (clean_for_typing(line) for line in text.splitlines())
        return re.sub(r"\n{3,}", "\n\n", "\n".join(lines)).strip("\n")
    text = unicodedata.normalize("NFKD", text.translate(_REPLACEMENTS))
    text = text.translate(_REPLACEMENTS)
    # Split first so tabs and newlines become word breaks instead of vanishing.
    words = (
        "".join(c for c in word if " " < c <= "~") for word in text.split()
    )
    return " ".join(word for word in words if word)


def split_for_typing(text: str, limit: int) -> list[str]:
    """Cut text at spaces into pieces of at most `limit` characters.

    Joined with single spaces they give the text back, line breaks included. A
    word longer than the limit stays whole.
    """
    pieces: list[str] = []
    for word in filter(None, text.split(" ")):
        if pieces and len(pieces[-1]) + 1 + len(word) <= limit:
            pieces[-1] += " " + word
        else:
            pieces.append(word)
    return pieces
