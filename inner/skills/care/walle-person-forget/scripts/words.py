from __future__ import annotations

import contextlib
import datetime
import hashlib
import json
import re
from collections.abc import Collection
from pathlib import Path

ENTRY = "\n§\n"
GONE = "[deleted]"
SHORT = 3
LEAST = 5
NUMBER = 7
AROUND = 80
DAYS = ("%Y%m%d", "%d%m%Y", "%m%d%Y")
MOMENTS = {7: DAYS, 8: DAYS, 10: ("%Y%m%d%H",), 12: ("%Y%m%d%H%M",), 14: ("%Y%m%d%H%M%S",)}
YEARS = range(1900, 2100)
ADDRESS = re.compile(r"[^@\s]+@[^@\s]+|@[^@:\s]+:[^@\s]+")


def may_be_a_day(digits: str) -> bool:
    """Args:
        digits: the digits of a number.

    Returns:
        Whether somebody may have written a day that way, such as 20261223 or 23122026, also with the time behind it.
    """
    for order in MOMENTS[len(digits)] if len(digits) in MOMENTS else ():
        with contextlib.suppress(ValueError):
            if datetime.datetime.strptime(digits, order).year in YEARS:
                return True
    return False


def certain(word: str) -> bool:
    """Args:
        word: a name or a contact of a person.

    Returns:
        Whether it means this person and nothing else: an address, a long number, unless it is digits and signs alone
        and could be a day, or a full name with capital letters.
    """
    parts = word.split()
    full = len(parts) > 1 and parts[0][0].isupper() and parts[-1][0].isupper()
    digits = "".join(filter(str.isdigit, word))
    day = may_be_a_day(digits) and not any(map(str.isalpha, word))
    number = len(digits) >= NUMBER and not day
    return full or number or ADDRESS.fullmatch(word) is not None


def forms(words: set[str], others: set[str]) -> str:
    """Args:
        words: names and contacts.
        others: the words of the other records; "Jens" is no "Jen" with an s when somebody is called that.

    Returns:
        A pattern for each of them, also with an s at its end and in the way JSON writes it.
    """
    both = words | {word + "s" for word in words if (word + "s").casefold() not in others}
    written = both | {json.dumps(word)[1:-1] for word in both}
    return "|".join(map(re.escape, sorted(written, key=len, reverse=True)))


def loose(words: set[str], others: set[str], flags: int) -> re.Pattern:
    return re.compile(rf"(?<!\w)(?:{forms(words, others)})(?:['’]s)?(?!\w)", flags)


def strict(words: set[str], consent: str, others: set[str]) -> re.Pattern:
    """Args:
        words: names and contacts of the person.
        consent: the time of their consent.
        others: the words of the other records.

    Returns:
        What finds only the certain ones: a full name in the spelling of the record, and never a part of a longer
        name or address.
    """
    full = {word for word in words if certain(word) and " " in word}
    rest = {word for word in words if certain(word) and " " not in word} | {consent}
    groups = [f"(?i:{forms(rest, others)})", *([forms(full, others)] if full else [])]
    return re.compile(rf"(?<![\w.%-])(?:{'|'.join(groups)})(?:['’]s)?(?![\w@])(?![.-]\w)")


class Search:
    def __init__(self, words: set[str], consent: str, others: set[str]):
        self.words, self.consent, self.others = words, consent, others
        self.any = loose({*words, consent}, others, re.IGNORECASE)
        self.same = loose({*words, consent}, others, 0)
        self.sure = strict(words, consent, others)
        self.doubted = False
        self.chosen: set[str] = set()
        self.file, self.place, self.careful = Path(), "", False
        self.open: dict[str, tuple[bool, str]] = {}
        self.kept: set[Path] = set()
        self.closed: set[Path] = set()
        self.long: set[Path] = set()
        self.synced: set[Path] = set()
        self.failed: list[str] = []

    def enter(self, file: Path, careful: bool) -> None:
        """Args:
            file: the next file, below the data folder.
            careful: whether only certain words go there and nobody is asked, as in a program or a setting.
        """
        self.file, self.place, self.careful = file, str(file), careful

    def ask_about_everything(self) -> None:
        self.sure, self.doubted = strict(set(), self.consent, self.others), True

    def about(self, text: str, shown: str) -> bool:
        """Args:
            text: a line, an entry, a message or a name, which stays or goes as a whole.
            shown: what the owner reads about it, empty for the words around the name.

        Returns:
            Whether it goes. One that may mean somebody or something else stays and is noted for the owner.
        """
        hit = self.any.search(text)
        if hit is None or self.sure.search(text):
            return hit is not None
        if self.careful:
            if self.same.search(text):
                self.kept.add(self.file)
            return False
        return self.decided(text, shown or self.near(text), self.same.search(text) is None)

    def decided(self, text: str, shown: str, other: bool) -> bool:
        """Args:
            text: what the owner decides about, as a whole.
            shown: what the owner reads about it.
            other: whether the word is written in another way than the name.

        Returns:
            Whether it goes, because the owner chose it. Otherwise it is noted for the owner.
        """
        mark = hashlib.sha256(f"{self.place}\n{text.strip()}".encode(errors="backslashreplace")).hexdigest()
        if mark in self.chosen:
            return True
        self.open[mark] = (other, f"{self.place}: {' '.join(shown.split())}")
        return False

    def near(self, text: str) -> str:
        hit = self.any.search(text)
        return text[max(0, hit.start() - AROUND) : hit.end() + AROUND] if hit else ""

    def excerpts(self, lines: Collection[str]) -> str:
        """Args:
            lines: lines that hold a word of the person, and that stay or go together.

        Returns:
            What the owner reads about them: the words around the name in each one.
        """
        return " | ".join(map(self.near, lines))

    def readable(self, value: object) -> str:
        """Args:
            value: a value of a database or a JSON file.

        Returns:
            Its text, empty when it has none. A number, and a name in bytes that are no text, count from five signs on.
        """
        if isinstance(value, bytes):
            try:
                return value.decode()
            except UnicodeDecodeError:
                text = value.decode(errors="ignore")
                return text if any(len(hit[0]) >= LEAST for hit in self.any.finditer(text)) else ""
        if isinstance(value, int) and not isinstance(value, bool):
            return str(value) if len(str(value)) >= LEAST else ""
        return value if isinstance(value, str) else ""

    def row(self, *values: object) -> bool:
        """Args:
            values: the values of one row, such as a chat message, which stays or goes as a whole.

        Returns:
            Whether it goes.
        """
        return self.about("\n".join(text for text in map(self.readable, values) if self.any.search(text)), "")

    def chat(self, *values: object) -> bool:
        """Args:
            values: whom a chat between one person and walle is with. The owner reads all of it.

        Returns:
            Whether the whole chat goes.
        """
        return self.about("\n".join(filter(None, map(self.readable, values))), "")

    def nameless(self, value: object) -> object:
        return self.any.sub(GONE, value) if isinstance(value, str) else value

    def certainly(self, *values: object) -> bool:
        return any(self.sure.search(self.readable(value)) for value in values)

    def value(self, value: object) -> object:
        """Args:
            value: a value of a database or a JSON file.

        Returns:
            What takes its place; a number or a packed value goes as a whole.
        """
        if isinstance(value, str):
            return self.text(value)
        if not self.about(self.readable(value), ""):
            return value
        return b"" if isinstance(value, bytes) else GONE

    def item(self, value: object) -> object:
        """Args:
            value: a value read from JSON.

        Returns:
            The value without what is about the person.
        """
        if isinstance(value, dict):
            keys = {key: self.any.sub(GONE, key) if self.about(key, "") else key for key in value}
            return {keys[key]: self.item(part) for key, part in value.items()}
        if isinstance(value, list):
            return [self.item(part) for part in value]
        return self.value(value)

    def entries(self, text: str) -> str:
        return ENTRY.join(entry for entry in text.split(ENTRY) if not self.about(entry, ""))

    def text(self, text: str) -> str:
        """Args:
            text: any text.

        Returns:
            The text without the entries, lines or sentences about the person; an identifier loses only the name.
        """
        if self.any.search(text) is None:
            return text
        if text.lstrip()[:1] in ("{", "["):
            with contextlib.suppress(ValueError):
                old = json.loads(text)
                new = self.item(old)
                return text if new == old else json.dumps(new, ensure_ascii=False)
        if ENTRY in text:
            return self.entries(text)
        if "\n" in text:
            return "".join(line for line in text.splitlines(keepends=True) if not self.about(line, ""))
        if not self.about(text, ""):
            return text
        return GONE if len(text.split()) > SHORT else self.any.sub(GONE, text)
