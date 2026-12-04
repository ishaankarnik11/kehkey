"""Small tools the checks share: words, their stems, and what a speaker corrected."""

import re

from .numbers import is_number_or_unit

# Words that carry little meaning on their own, so grammar fixes may change them.
SMALL_WORDS = set(
    "a an the and or but so if then than that this these those there here is am are was were "
    "be been being do does did have has had will would shall should can could may might must "
    "to of in on at for with from by as it its i you he she we they me him her us them my your "
    "his our their not no yes also just very please um uh like okay ok well now some any all "
    "what which who how when where why about into onto upon "
    # Said to announce a correction, and rightly removed with it.
    "sorry actually".split())
# Words that take back what was just said.
ANNOUNCES = re.compile(
    r"\b(?:sorry|actually|i mean|no wait|scratch that|make that|rather|correction)\b|"
    r"\b(?:no|wait),", re.IGNORECASE)


def words(text: str) -> list[str]:
    return re.findall(r"[a-z0-9]+(?:'[a-z]+)?", text.lower().replace("’", "'"))


def stem(word: str) -> str:
    word = word.replace("'", "")
    for ending in ("ing", "ed", "es", "s"):
        if word.endswith(ending) and len(word) - len(ending) >= 3:
            word = word[: -len(ending)]
            break
    return word.rstrip("e") if len(word) > 3 else word


def stems(text: str) -> list[str]:
    return [stem(word) for word in words(text.replace("-", " "))]


def content(text: str) -> set[str]:
    """The stems of the words that carry meaning. Numbers and money are left out:
    they are checked on their own, whether written as words or figures."""
    return {
        stem(w) for w in words(text.replace("-", " "))
        if w not in SMALL_WORDS and not w[0].isdigit() and not is_number_or_unit(w)
    }


def figures(text: str) -> set[str]:
    return set(re.findall(r"\d+", re.sub(r"(?<=\d),(?=\d)", "", text)))


def taken_back(text: str) -> set[str]:
    """What the speaker may have withdrawn: the words just before each correction."""
    gone: set[str] = set()
    for correction in ANNOUNCES.finditer(text):
        before = " ".join(words(text[: correction.start()])[-8:])
        gone |= content(before) | figures(before) | content(correction[0])
    return gone
