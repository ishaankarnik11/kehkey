"""Changes with one right answer, done by code rather than a model."""

import json
import logging
import re
from pathlib import Path

log = logging.getLogger(__name__)

# Sounds that carry no meaning. Words such as "like" or "ah" can, so they are
# left to the model.
_SOUND = r"(?<![\w'-])(?:u+h+m*|u+m+|e+r+m+)(?![\w'-])"
_FILLER = re.compile(_SOUND, re.IGNORECASE)
# One or more of them opening a sentence, with the word that then starts it.
_OPENING_FILLER = re.compile(rf"(^\s*|[.!?]\s+)(?:{_SOUND}[\s,.;]+)+(\w)", re.IGNORECASE)

_ENDINGS = r"(?:com|in|org|net|co|io|edu|gov|uk|ai)"
# The word "dot", or a written one inside a name: not one ending a sentence.
_DOT = r"(?:\s+dot\s+|\.(?=[a-z0-9]))"
# "alex at the rate gmail dot com". The local part may contain spoken dots and
# underscores, but no other spaces, so the words before it are left alone.
_SPOKEN_EMAIL = re.compile(
    rf"\b(?P<local>[a-z0-9_]+(?:(?:\s+dot\s+|\.|\s+underscore\s+)[a-z0-9_]+)*)"
    # Speech-to-text may run these together: "alex at therategmail.com".
    rf"(?:\s+at\s*the\s*rate\s*|\s*@\s*)"
    rf"(?P<domain>[a-z0-9-]+(?:{_DOT}[a-z0-9-]+)*?)"
    rf"(?P<ending>(?:{_DOT}{_ENDINGS})+)\b",
    re.IGNORECASE,
)
# The same, run together as one word: "alexattherategmaildotcom".
_JOINED_EMAIL = re.compile(
    rf"\b(?P<local>[a-z0-9._]+?)attherate(?P<domain>[a-z0-9-]+?)"
    rf"(?P<ending>(?:(?:dot|\.){_ENDINGS})+)\b",
    re.IGNORECASE,
)
_WEBSITE = re.compile(
    rf"\bwww{_DOT}(?P<name>[a-z0-9-]+(?:{_DOT}[a-z0-9-]+)*?)"
    rf"(?P<ending>(?:{_DOT}{_ENDINGS})+)\b",
    re.IGNORECASE,
)
_ADDRESS = re.compile(r"[\w.+-]+@[\w-]+(?:\.[\w-]+)+|\bwww\.[\w-]+(?:\.[\w-]+)+")


def _dots(part: str) -> str:
    part = re.sub(r"\s+underscore\s+", "_", part, flags=re.IGNORECASE)
    return re.sub(r"\s+dot\s+", ".", part, flags=re.IGNORECASE)


def _email(match: re.Match) -> str:
    return f"{_dots(match['local'])}@{_dots(match['domain'])}{_dots(match['ending'])}".lower()


def _joined_email(match: re.Match) -> str:
    local = re.sub(r"(?<=\w\w)dot(?=\w\w)", ".", match["local"], flags=re.IGNORECASE)
    ending = re.sub(r"dot", ".", match["ending"], flags=re.IGNORECASE)
    return f"{local}@{match['domain']}{ending}".lower()


def addresses(text: str) -> str:
    """Write spoken email and web addresses properly."""
    text = _JOINED_EMAIL.sub(_joined_email, text)
    text = _SPOKEN_EMAIL.sub(_email, text)
    return _WEBSITE.sub(lambda m: f"www.{_dots(m['name'])}{_dots(m['ending'])}".lower(), text)


def remove_fillers(text: str) -> str:
    """Drop "um", "uh" and "erm", and tidy the punctuation they leave."""
    if not _FILLER.search(text):
        return text
    cleaned = _OPENING_FILLER.sub(lambda m: m[1] + m[2].upper(), text)
    cleaned = _FILLER.sub("", cleaned)
    cleaned = re.sub(r"\s+([,.!?;:])", r"\1", cleaned)
    cleaned = re.sub(r",(?:\s*,)+", ",", cleaned)
    cleaned = re.sub(r"([.!?])\s*[,;]", r"\1", cleaned)
    cleaned = re.sub(r"[,;]\s*(?=[.!?])", "", cleaned)
    return " ".join(cleaned.split()).lstrip(",.;: ")


class Dictionary:
    """The speaker's own phrases, such as "insert my email", and what to type.

    Kept in a private file: {"phrases": {"insert my email": "..."}}.
    """

    def __init__(self, phrases: dict[str, str] | None = None) -> None:
        # Longest first, so a phrase inside a longer one does not win.
        self._rules = [
            (re.compile(rf"(?<!\w){re.escape(said)}(?!\w)", re.IGNORECASE), typed)
            for said, typed in sorted((phrases or {}).items(), key=lambda p: -len(p[0]))
            if said.strip()
        ]

    @classmethod
    def load(cls, path: Path) -> "Dictionary":
        if not path.is_file():
            return cls()
        try:
            phrases = json.loads(path.read_text(encoding="utf-8-sig"))["phrases"]
            if not all(isinstance(k, str) and isinstance(v, str) for k, v in phrases.items()):
                raise ValueError("phrases must map text to text")
        except (OSError, ValueError, KeyError, TypeError, AttributeError) as error:
            raise ValueError(f"Cannot read the dictionary {path}: {error}") from error
        log.info("Dictionary: %d phrase(s) from %s", len(phrases), path.name)
        return cls(phrases)

    def apply(self, text: str) -> str:
        for pattern, typed in self._rules:
            text = pattern.sub(lambda _: typed, text)
        return text


def find_addresses(text: str) -> list[str]:
    return _ADDRESS.findall(text)


def protect(text: str) -> tuple[str, list[str]]:
    """Swap addresses for markers, so a model cannot alter them."""
    items: list[str] = []

    def mark(match: re.Match) -> str:
        items.append(match[0])
        return f"ITEM{len(items)}X"

    return _ADDRESS.sub(mark, text), items


def restore(text: str, items: list[str]) -> str:
    for number, item in enumerate(items, 1):
        text = re.sub(rf"ITEM{number}X", lambda _: item, text, flags=re.IGNORECASE)
    return text
