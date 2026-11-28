"""Reduce transcripts to characters a US-layout keyboard can type.

Applied to every provider's output, so the device never has to care which
speech-to-text service produced the text.
"""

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
    }
)


def clean_for_typing(text: str) -> str:
    """Return printable ASCII with single spaces and no line breaks.

    Line breaks are removed on purpose: typing Enter could send a message or
    run a command on the paired device.
    """
    text = unicodedata.normalize("NFKD", text.translate(_REPLACEMENTS))
    text = text.translate(_REPLACEMENTS)
    # Split first so tabs and newlines become word breaks instead of vanishing.
    words = (
        "".join(c for c in word if " " < c <= "~") for word in text.split()
    )
    return " ".join(word for word in words if word)
