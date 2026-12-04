"""What a rewrite must still hold. Looser than the "light" checks, as grammar and
wording may change, so it can prove less: read what is typed.
"""

import difflib
import re

from .checks import without_list_numbers, words
from .numbers import invented_numbers, lost_units
from .rules import find_addresses
from .wording import content, figures, stems, taken_back

# A list mark at the start of a line, and the ways a speaker numbers items.
_MARK = re.compile(r"^\s*(?:[-*]|(?P<number>\d{1,2})[.)])\s+")
_NUMBERING = {
    word: number
    for names in ("one two three four five six seven eight nine ten",
                  "first second third fourth fifth sixth seventh eighth ninth tenth")
    for number, word in enumerate(names.split(), 1)
} | {str(number): number for number in range(1, 21)}
# Signs that the speaker corrected themselves.
_CORRECTION = re.compile(
    r"\b(?:no|sorry|actually|i mean|scratch that|make that|wait|rather|correction)\b",
    re.IGNORECASE)
# Words that announce a correction, which a finished text should not keep.
_LEFT_OVER = re.compile(
    r"\b(?:no,? sorry|sorry,? no|actually,? sorry|sorry,? actually|no,? wait|scratch that|"
    r"make that)\b|, i mean,", re.IGNORECASE)
_NEGATION = re.compile(r"\b(?:not|never|cannot|\w+n't|cant|dont|wont|isnt|didnt|doesnt)\b",
                       re.IGNORECASE)


def confirmed_mistakes(mistakes: list, before: str, after: str) -> list[str]:
    """The reviewer's claims that the two texts bear out.

    A small model often reports what is not there, so each claim must quote words
    that carry meaning and really are missing from, or present in, the rewrite.
    """
    def plain(text: str) -> str:
        return " ".join(words(text))

    heard, typed = content(before), content(after)
    withdrawn = taken_back(before)
    said = stems(before)

    def was_said(quoted: str) -> bool:
        part = stems(quoted)
        return any(said[i : i + len(part)] == part for i in range(len(said) - len(part) + 1))

    confirmed = []
    for mistake in mistakes:
        problem, quoted = str(mistake["problem"]), str(mistake["words"])
        meant = content(quoted)
        if problem == "missing":
            gone = (meant & heard - typed) | (figures(quoted) - figures(after))
            # What the speaker corrected away is rightly gone.
            true = bool(gone) and not gone <= withdrawn
        elif problem == "nonsense" and was_said(quoted):
            true = False  # the speaker, or speech-to-text, put it that way
        elif plain(quoted) and f" {plain(quoted)} " in f" {plain(after)} ":
            # Only grammar words: not a matter of meaning.
            true = bool(meant - heard) if problem == "added" else bool(meant)
        else:
            true = False
        if true:
            confirmed.append(f"{problem.replace('_', ' ')}: '{quoted}' ({mistake.get('why', '')})")
    return confirmed


def apply_layout(text: str, laid_out: str) -> str | None:
    """`text` with the line breaks and list marks of `laid_out`, in its own words.

    The formatter's words are used only to find where each line begins, so
    whatever it adds or rewords is ignored. A spoken number or "and" that it
    replaced with an item's mark is dropped. None if what it sent back is not
    this text.
    """
    ours = text.split()
    theirs: list[str] = []
    lines: list[tuple[int, int, bool, str]] = []  # (from, to) in theirs, gap, mark
    gap = False
    for line in laid_out.split("\n"):
        mark = _MARK.match(line)
        tokens = (line[mark.end():] if mark else line).split()
        if not tokens:
            gap = True
            continue
        shown = "" if not mark else f"{mark['number']}. " if mark["number"] else "- "
        lines.append((len(theirs), len(theirs) + len(tokens), gap, shown))
        theirs += tokens
        gap = False

    def key(token: str) -> str:
        return re.sub(r"[^a-z0-9]", "", token.lower())

    matcher = difflib.SequenceMatcher(
        a=[key(t) for t in ours], b=[key(t) for t in theirs], autojunk=False)
    where = {
        block.b + k: block.a + k
        for block in matcher.get_matching_blocks() for k in range(block.size)}
    matched = set(where.values())
    # "and" and spoken numbers may rightly go, so they do not count.
    needed = {i for i, t in enumerate(ours) if key(t) != "and" and key(t) not in _NUMBERING}
    if len(matched & needed) < 0.85 * len(needed):
        return None

    # position in ours: gap before, item mark, their first word, colon before
    breaks: dict[int, tuple[bool, str, str, bool]] = {}
    dropped: set[int] = set()
    for first, last, gap, shown in lines:
        found = next((where[j] for j in range(first, last) if j in where), None)
        if found is None:
            continue
        # Words of ours that the formatter left out just before the line's start.
        begin = found
        while begin > 0 and begin - 1 not in matched:
            begin -= 1
        if shown:
            number = int(shown[:-2]) if shown[0].isdigit() else 0
            for position in range(begin, found):
                word = key(ours[position])
                if word == "and" or (number and _NUMBERING.get(word) == number):
                    dropped.add(position)
        begin = next((p for p in range(begin, found) if p not in dropped), found)
        colon = first > 0 and theirs[first - 1].endswith(":")
        breaks[begin] = (gap, shown, theirs[first], colon)

    output: list[str] = []
    current: list[str] = []
    in_item = False
    for position, token in enumerate(ours):
        if position in dropped:
            continue
        if position in breaks:
            gap, shown, their_word, colon = breaks[position]
            if their_word[:1].isupper() and key(their_word) == key(token):
                token = token[:1].upper() + token[1:]
            if current:
                line = " ".join(current)
                # No comma left hanging at the end of a list item or before one.
                if shown or in_item:
                    line = line.rstrip(",;")
                if colon and line[-1] not in ".:!?":
                    line += ":"  # introducing a list
                output.append(line)
                if gap:
                    output.append("")
            current, in_item = [shown + token], bool(shown)
        else:
            current.append(token)
    if current:
        line = " ".join(current)
        output.append(line.rstrip(",;") if in_item else line)
    return "\n".join(output)


def check_rewrite(before: str, after: str) -> str | None:
    """Why a rewrite must not be used, or None."""
    if not words(after):
        return "returned nothing"
    lowered = after.lower()
    if any(address.lower() not in lowered for address in find_addresses(before)):
        return "lost an address"
    plain = without_list_numbers(after)
    if figures := invented_numbers(before, plain):
        return f"added numbers ({', '.join(figures[:3])})"
    if units := lost_units(before, after):
        return f"lost {', '.join(units)}"
    if (left := _LEFT_OVER.search(after)) and _LEFT_OVER.search(before):
        return f"kept the correction ('{left[0].strip(', ')}')"
    # A speaker who corrects themselves takes words, numbers and "no"s away.
    corrected = bool(_CORRECTION.search(before))
    if not corrected:
        # A figure may be written out ("2" as "two"), but not disappear.
        if lost := invented_numbers(after, without_list_numbers(before)):
            return f"lost numbers ({', '.join(lost[:3])})"
        if len(_NEGATION.findall(after)) < len(_NEGATION.findall(before)):
            return "removed a 'not'"
    said, written = content(before), content(after)
    # Most of what was said must still be there. A word put right ("goed" to
    # "went") is one out and one in, so judge what went without replacement, and
    # separately how much was swapped.
    missing, added = said - written, written - said
    lost = len(missing) - len(added) > max(1, (0.45 if corrected else 0.3) * len(said))
    swapped = len(missing) > max(2, (0.6 if corrected else 0.5) * len(said))
    if said and (lost or swapped):
        return f"left out too much ({', '.join(sorted(missing)[:4])})"
    # Little may be new: an answer or an invention is mostly new words.
    if len(added) > max(3, 0.3 * len(said)):
        return f"added too much ({', '.join(sorted(added)[:4])})"
    return None
