"""Checks that a rewrite shows only numbers and money that were actually said."""

import re

_SMALL = {word: n for n, word in enumerate(
    "zero one two three four five six seven eight nine ten eleven twelve thirteen "
    "fourteen fifteen sixteen seventeen eighteen nineteen".split())} | {"oh": 0}
_TENS = {word: 10 * n for n, word in enumerate(
    "twenty thirty forty fifty sixty seventy eighty ninety".split(), 2)}
_ORDINALS = {word: n for n, word in enumerate(
    "first second third fourth fifth sixth seventh eighth ninth tenth eleventh twelfth "
    "thirteenth fourteenth fifteenth sixteenth seventeenth eighteenth nineteenth "
    "twentieth".split(), 1)} | {"thirtieth": 30}
_SCALES = {"thousand": 1_000, "lakh": 100_000, "million": 1_000_000, "crore": 10_000_000,
           "billion": 1_000_000_000}
_REPEATS = {"double": 2, "triple": 3}
_NUMBER_TOKENS = {*_SMALL, *_TENS, *_ORDINALS, *_SCALES, *_REPEATS, "hundred", "and"}
_CLOCK = re.compile(
    r"o'?\s?clock|\bp\.?m\b|\ba\.m\b|(?:\d|one|two|three|four|five|six|seven|eight|nine|ten|"
    r"eleven|twelve)\s*am\b")
# Money and percentages: how each is said, and how it may be written.
_UNITS = {
    "rupees": (r"\brupees?\b|\brs(?![a-z])|₹", r"rupee|\brs(?![a-z])|₹|\binr(?![a-z])"),
    "dollars": (r"\bdollars?\b|\$", r"dollar|\$|\busd(?![a-z])"),
    "euros": (r"\beuros?\b|€", r"euro|€|\beur(?![a-z])"),
    "pounds": (r"\bpounds?\b|£", r"pound|£|\bgbp(?![a-z])|\blbs?\b"),
    "percent": (r"\bper ?cent\b|%", r"per ?cent|%"),
}


def _ungrouped(text: str) -> str:
    """"25,000" and "1,00,000" without their commas."""
    return re.sub(r"(?<=\d),(?=\d)", "", text.lower())


def _value(tokens: list[str]) -> str | None:
    """The digits for one spoken number, or None if the words are not one number."""
    if len(tokens) == 1 and tokens[0].isdigit():
        return tokens[0]
    total = current = 0
    for position, token in enumerate(tokens):
        if token == "and":
            previous = tokens[position - 1] if position else ""
            if (previous != "hundred" and previous not in _SCALES) or position == len(tokens) - 1:
                return None
            continue
        number = _SMALL.get(token, _TENS.get(token, _ORDINALS.get(token)))
        if number is not None:
            tail = current % 100
            # Only a unit may follow a ten: "twenty five", not "five twenty".
            if tail and not (tail >= 20 and tail % 10 == 0 and 0 < number < 10):
                return None
            if (number == 0 and len(tokens) > 1) or (
                    token in _ORDINALS and position != len(tokens) - 1):
                return None
            current += number
        elif token == "hundred":
            if current >= 100:
                return None
            current = (current or 1) * 100
        elif token in _SCALES:
            total += (current or 1) * _SCALES[token]
            current = 0
        else:
            return None
    return str(total + current)


def _spells(run: list[str], start: int, digits: str) -> bool:
    """Whether the spoken numbers from `start`, written one after another, give
    `digits`: "twenty twenty six" gives 2026, "nine eight" gives 98."""
    options = []
    if run[start] in _REPEATS and start + 1 < len(run):
        single = _value([run[start + 1]])
        if single and len(single) == 1:
            options.append((single * _REPEATS[run[start]], start + 2))
    for end in range(start + 1, len(run) + 1):
        if (value := _value(run[start:end])) is not None:
            options.append((value, end))
    return any(
        digits == value
        or (digits.startswith(value) and end < len(run) and _spells(run, end, digits[len(value):]))
        for value, end in options
    )


def invented_numbers(before: str, after: str) -> list[str]:
    """Figures in `after` that nothing said in `before` accounts for.

    This does not prove each figure is in the right place, only that it was said.
    """
    said = _ungrouped(before)
    runs: list[list[str]] = [[]]
    for token in re.findall(r"\d+|[a-z]+", said):
        if token.isdigit() or token in _NUMBER_TOKENS:
            runs[-1].append(token)
        elif runs[-1]:
            runs.append([])
    written = _ungrouped(after)
    if _CLOCK.search(said):
        written = re.sub(r"(?<=\d):00(?!\d)", "", written)  # "five pm" as 5:00 pm
    for clock in _spoken_times(said):
        written = re.sub(rf"(?<!\d){clock}(?!\d)", "", written)
    return [
        digits for digits in re.findall(r"\d+", written)
        if not any(_spells(run, start, digits) for run in runs for start in range(len(run)))
    ]


def _spoken_times(said: str) -> list[str]:
    """"half past four" as 4:30, "quarter to nine" as 8:45."""
    times = []
    for part, direction, hour in re.findall(r"\b(half|quarter) (past|to) (\d{1,2}|[a-z]+)\b", said):
        number = int(hour) if hour.isdigit() else _SMALL.get(hour, 0)
        if not 1 <= number <= 12 or (part, direction) == ("half", "to"):
            continue
        if direction == "to":
            number = number - 1 or 12
            times.append(f"{number}[:.]45")
        else:
            times.append(f"{number}[:.]{30 if part == 'half' else 15}")
    return times


def spelled(figure: str) -> list[str]:
    """The single words for a figure: "3" gives three (and third)."""
    if not figure.isdigit():
        return []
    return [
        word for words in (_SMALL, _TENS, _ORDINALS) for word, value in words.items()
        if value == int(figure) and word != "oh"
    ]


def is_number_or_unit(word: str) -> bool:
    """A number word, or the name of a currency or percentage."""
    return word in _NUMBER_TOKENS or word in {
        "rupee", "rupees", "rs", "inr", "dollar", "dollars", "euro", "euros", "pound",
        "pounds", "percent", "per", "cent"}


def one_word_per_number(text: str) -> int:
    """How many words there are, counting a run of number words or digits once."""
    count, in_number = 0, False
    for token in re.findall(r"\d+|[a-z]+(?:'[a-z]+)?", _ungrouped(text)):
        number = token.isdigit() or token in _NUMBER_TOKENS - {"and"}
        count += not (number and in_number)
        in_number = number
    return count


def lost_units(before: str, after: str) -> list[str]:
    """Money or percentages that were said and are no longer written at all."""
    said, written = before.lower(), after.lower()
    return [
        unit for unit, (heard, shown) in _UNITS.items()
        if re.search(heard, said) and not re.search(shown, written)
    ]
