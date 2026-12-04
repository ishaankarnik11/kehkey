"""Code that decides whether a model's edit may be used.

A prompt asks; this enforces. A refused edit leaves the earlier text, so a model
that answers, rewrites or follows an instruction in the dictation types nothing
of its own. The checks cannot prove that the meaning is unchanged.
"""

import re
from collections import Counter

from .numbers import (
    invented_numbers, is_number_or_unit, lost_units, one_word_per_number, spelled)
from .rules import find_addresses
from .wording import SMALL_WORDS, stem, taken_back, words

# Losing one of these can turn a sentence round.
_NEGATIONS = {
    "not", "never", "don't", "doesn't", "didn't", "can't", "cannot", "won't", "isn't",
    "aren't", "wasn't", "weren't", "shouldn't", "couldn't", "wouldn't", "haven't", "hasn't",
}
# The only words the punctuation step may remove.
PUNCTUATION_WORDS = {
    "comma", "full", "stop", "period", "question", "exclamation", "mark", "point", "colon",
    "semicolon",
}


def _common(before: str, after: str) -> str | None:
    """Rules for every model step."""
    if not words(after):
        return "returned nothing"
    for marker in re.findall(r"ITEM\d+X", before):
        if marker.lower() not in after.lower():
            return "lost an address"
    added = Counter(words(after)) - Counter(words(before))
    if added:
        return f"added words ({', '.join(sorted(added)[:3])})"
    return None


def check_corrections(before: str, after: str) -> str | None:
    """Why a clean-up edit must not be used, or None. Only removal is allowed."""
    if reason := _common(before, after):
        return reason
    old, new = Counter(words(before)), Counter(words(after))
    if any(new[word] < old[word] for word in _NEGATIONS):
        return "removed a 'not'"
    # A correction can replace most of a short sentence, but not of a long one.
    keep = 0.5 if len(words(before)) >= 12 else 0.25
    if len(words(after)) < keep * len(words(before)):
        return "removed too much"
    return None


# Spoken or unpunctuated forms, and what a normaliser may write for them.
_WRITTEN_AS = {
    "gonna": "going to", "wanna": "want to", "gotta": "got to", "kinda": "kind of",
    "sorta": "sort of", "okay": "ok", "ok": "okay", "im": "i am", "ive": "i have",
    "youre": "you are", "theyre": "they are", "thats": "that is", "theres": "there is",
    "its": "it is", "cant": "can not cannot", "cannot": "can not", "dont": "do not",
    "doesnt": "does not", "didnt": "did not", "wont": "will not", "isnt": "is not",
    "arent": "are not", "wasnt": "was not", "werent": "were not", "shouldnt": "should not",
    "couldnt": "could not", "wouldnt": "would not", "havent": "have not", "hasnt": "has not",
    "rupees": "rs inr", "rupee": "rs inr", "dollars": "usd", "euros": "eur",
    "pounds": "gbp lbs", "centimeters": "cm", "meters": "m", "kilometers": "km",
    "kilograms": "kg kgs kilos", "minutes": "mins min", "hours": "hrs hr",
    # And short forms written out.
    "cm": "centimeters", "mm": "millimeters", "km": "kilometers", "kms": "kilometers",
    "kg": "kilograms kilos", "kgs": "kilograms kilos", "g": "grams", "gm": "grams",
    "gms": "grams", "grams": "gms gm g", "ml": "millilitres milliliters", "min": "minutes minute",
    "mins": "minutes", "hr": "hour", "hrs": "hours", "rs": "rupees rupee",
    "gb": "gigabytes", "tb": "terabytes",
}
# Words a normaliser may drop wherever they are.
_FILLERS = set(
    "actually basically yeah yes okay ok well right just really like know mean sorry hmm mm "
    "oh uh um erm kind sort literally".split())


def _plain_words(text: str) -> list[str]:
    return [word.replace("'", "") for word in words(text)]


def without_list_numbers(text: str) -> str:
    """Drop "1.", "2." at the start of lines where they only number a list."""
    marker = re.compile(r"(?m)^[ \t]*(\d{1,2})[.)][ \t]+")
    numbers = [int(n) for n in marker.findall(text)]
    # Counting up from one, they are the model's numbering and not a said figure.
    if len(numbers) < 2 or numbers != list(range(1, len(numbers) + 1)):
        return text
    return marker.sub("", text)


def dropped_words(before: str, after: str) -> list[str]:
    """Words with a meaning of their own that went, and that nothing accounts for.

    A word may go if it is a filler, if it is still there elsewhere (a repeat),
    if it was corrected away, or if it is now written differently.
    """
    said = words(before.replace("-", " "))
    typed = words(after.replace("-", " "))
    kept = {stem(word) for word in typed}
    # "esp thirty two" as "ESP32", "e mail" as "email".
    kept.update(stem(re.sub(r"\d+", "", word)) for word in typed if not word.isdigit())
    for size in (2, 3):
        for start in range(len(said) - size + 1):
            if "".join(said[start : start + size]) in typed:
                kept.update(stem(word) for word in said[start : start + size])
    withdrawn = taken_back(before)
    gone = []
    for word in said:
        if (
            len(word) < 2 or word[0].isdigit() or stem(word) in kept or stem(word) in withdrawn
            or word in SMALL_WORDS or word in _FILLERS or word in PUNCTUATION_WORDS
            or is_number_or_unit(word)
            or word.endswith(("n't", "'m", "'re", "'ve", "'ll", "'d"))
        ):
            continue
        written = _WRITTEN_AS.get(word.replace("'", ""), "").split()
        if written and (
            all(w in SMALL_WORDS for w in written) or any(stem(w) in kept for w in written)
        ):
            continue
        gone.append(word)
    return list(dict.fromkeys(gone))


def check_normalised(before: str, after: str) -> str | None:
    """Why a normaliser's rewrite must not be used, or None.

    Unlike the edits above it may write numbers as digits and add apostrophes,
    but it may not bring in other words or figures.
    """
    after = without_list_numbers(after)
    old, new = _plain_words(before), _plain_words(after)
    if not new:
        return "returned nothing"
    lowered = after.lower()
    if any(address.lower() not in lowered for address in find_addresses(before)):
        return "lost an address"

    known = set(old)
    for word in old:
        known.update(_WRITTEN_AS.get(word, "").split())
    # Neighbouring words may be written as one: "e mail", "do nt".
    known.update(a + b for a, b in zip(old, old[1:]))
    # And "can't" may be written out.
    known.update(part for word in new if word in old for part in _WRITTEN_AS.get(word, "").split())
    # A figure may be spelled out: "3 things" as "three things".
    known.update(word for figure in old for word in spelled(figure))
    added = []
    for word in new:
        if word in known or any(c.isdigit() for c in word):  # figures are judged below
            continue
        # "don't" for "do not", "I'm" for "I am".
        if all(part in known for part in _WRITTEN_AS.get(word, "?").split() if part != "cannot"):
            continue
        added.append(word)
    if added:
        return f"added words ({', '.join(sorted(set(added))[:3])})"
    if figures := invented_numbers(before, after):
        return f"added numbers ({', '.join(figures[:3])})"
    if units := lost_units(before, after):
        return f"lost {', '.join(units)}"

    def negations(tokens: list[str]) -> int:
        return sum(t == "never" or "not" in _WRITTEN_AS.get(t, t).split() for t in tokens)

    if negations(new) < negations(old):
        return "removed a 'not'"
    # Judged with each spoken number as one word: "nine eight seven" is rightly
    # written as one.
    said, written = one_word_per_number(before), one_word_per_number(after)
    if said >= 12 and written < 0.4 * said:
        return "removed too much"
    if gone := dropped_words(before, after):
        return f"dropped words ({', '.join(gone[:4])})"
    return None


def check_punctuation(before: str, after: str) -> str | None:
    """Why a punctuation edit must not be used, or None."""
    if reason := _common(before, after):
        return reason
    removed = Counter(words(before)) - Counter(words(after))
    others = sorted(set(removed) - PUNCTUATION_WORDS)
    if others:
        return f"removed words ({', '.join(others[:3])})"
    return None
