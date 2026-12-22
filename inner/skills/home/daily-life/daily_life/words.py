import re
import unicodedata
from dataclasses import dataclass
from decimal import Decimal

from . import DailyError

MAX_COUNT = {"": 999, "g": 99999, "kg": 999, "ml": 99999, "l": 999}
MAX_NAME = 80
UNITS = tuple(filter(None, MAX_COUNT))
NUMBERS = {
    "a": 1,
    "an": 1,
    "one": 1,
    "two": 2,
    "three": 3,
    "four": 4,
    "five": 5,
    "six": 6,
    "seven": 7,
    "eight": 8,
    "nine": 9,
    "ten": 10,
    "eleven": 11,
    "twelve": 12,
    "ein": 1,
    "eine": 1,
    "einen": 1,
    "eins": 1,
    "zwei": 2,
    "zwo": 2,
    "drei": 3,
    "vier": 4,
    "fünf": 5,
    "sechs": 6,
    "sieben": 7,
    "acht": 8,
    "neun": 9,
    "zehn": 10,
    "elf": 11,
    "zwölf": 12,
}
DIGITS = re.compile(r"(\d{1,9}(?:[.,]\d{1,3})?)[x×]?")
GLUED = re.compile(rf"(\d{{1,9}}(?:[.,]\d{{1,3}})?)({'|'.join(UNITS)})", re.IGNORECASE)


@dataclass(frozen=True)
class Item:
    count: Decimal
    unit: str
    name: str
    counted: bool = True

    @property
    def key(self):
        return self.unit, self.name.casefold()

    def times(self, count):
        return Item(count, self.unit, self.name)

    def __str__(self):
        # Exception: "six pack" alone would be read as six times "pack", so its number stays even when it is one.
        if self.count == 1 and not self.unit and split(self.name.split())[0] is None:
            return self.name
        return " ".join(part for part in (plain(self.count), self.unit, self.name) if part)


def plain(count):
    return f"{count.normalize():f}"


def number(word):
    if match := DIGITS.fullmatch(word):
        return Decimal(match[1].replace(",", "."))
    known = NUMBERS.get(word.casefold())
    return None if known is None else Decimal(known)


def split(words):
    if len(words) > 1 and (glued := GLUED.fullmatch(words[0])):
        return Decimal(glued[1].replace(",", ".")), glued[2].lower(), words[1:]
    count = number(words[0]) if len(words) > 1 else None
    if count is None:
        return None, "", words
    if len(words) > 2 and words[1].casefold() in UNITS:
        return count, words[1].lower(), words[2:]
    return count, "", words[1:]


def understand(text):
    """
    Args:
        text: title of an entry, such as "2 milk" or "1500 g flour".

    Returns:
        The Item; counted tells whether there is a number.

    Raises:
        DailyError: there is no name or the number is zero.
    """
    clean = unicodedata.normalize("NFKC", text)
    words = "".join(char if char.isprintable() else " " for char in clean).split()
    if not words:
        raise DailyError("The entry has no name.")
    count, unit, rest = split(words)
    if count == 0:
        raise DailyError("The number must be more than 0.")
    return Item(Decimal(1) if count is None else count, unit, " ".join(rest), count is not None)


def parse(text):
    """
    Args:
        text: what somebody said or typed, such as "two milk" or "500 g flour".

    Returns:
        The Item; counted tells whether a number was said.

    Raises:
        DailyError: there is no name, or the name or the number is too long or too large.
    """
    item = understand(text)
    if len(item.name) > MAX_NAME:
        raise DailyError(f"The entry is longer than {MAX_NAME} letters.")
    if item.count > MAX_COUNT[item.unit]:
        raise DailyError(f"The number must not be over {MAX_COUNT[item.unit]}{' ' * bool(item.unit)}{item.unit}.")
    return item
