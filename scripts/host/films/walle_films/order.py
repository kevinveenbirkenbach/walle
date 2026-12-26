import hashlib
import json
import os
import re
import shutil
from dataclasses import dataclass
from pathlib import Path

NAME = re.compile(r"20\d\d-\d\d-\d\d_[a-z0-9][a-z0-9-]{0,59}")
PART = r"[A-Za-z0-9_][A-Za-z0-9_.-]*"
PAGE = re.compile(rf"(?:quelle/)?((?:{PART}/)*{PART}\.html)")
SUM = re.compile(r"([0-9a-f]{64}) [ *](?:\./)?(.+)")
NUMBERS = {
    "erstes_bild": (1, 1_000_000),
    "letztes_bild": (1, 1_000_000),
    "bilder_pro_sekunde": (1, 60),
    "breite": (16, 3840),
    "hoehe": (16, 2160),
}
MOST_PICTURES, MOST_FILES, MOST_BYTES, MOST_TEXT = 100_000, 5_000, 4_000_000_000, 1_000_000
PAPER, SUMS, DONE = "auftrag.json", "SHA256SUMS", "FERTIG"


class Refused(Exception):
    pass


class Incomplete(Exception):
    pass


@dataclass(frozen=True)
class Order:
    page: str
    first: int
    last: int
    rate: int
    width: int
    height: int

    @property
    def pictures(self):
        return self.last - self.first + 1


def files(folder):
    """Args:
        folder: an order as it came.

    Returns:
        The names of all its files, below the folder.
    """
    found, size = [], 0
    for home, below, names in os.walk(folder):
        for name in [*below, *names]:
            path = Path(home) / name
            if path.is_symlink() or not (path.is_dir() or path.is_file()):
                raise Refused(f"{path.relative_to(folder).as_posix()!a} ist keine einfache Datei")
        found += [(Path(home) / name).relative_to(folder).as_posix() for name in names]
        size += sum((Path(home) / name).stat().st_size for name in names)
        if len(found) > MOST_FILES or size > MOST_BYTES:
            raise Refused(f"mehr als {MOST_FILES} Dateien oder {MOST_BYTES // 10**9} GB")
    return found


def take(folder, target):
    """Args:
        folder: an order in the cloud, which may change at any time.
        target: gets a copy of it that nobody changes; it must not exist yet.
    """
    for name in files(folder):
        copy = target / name
        copy.parent.mkdir(parents=True, exist_ok=True)
        shutil.copyfile(folder / name, copy, follow_symlinks=False)
        if copy.is_symlink():
            raise Refused(f"{name!a} ist keine einfache Datei")


def text(path):
    if path.stat().st_size > MOST_TEXT:
        raise Refused(f"{path.name} ist zu groß")
    return path.read_text(encoding="utf-8", errors="replace")


def check_sums(folder):
    """Args:
        folder: the copy of an order.
    """
    if not (folder / SUMS).is_file():
        raise Incomplete(f"{SUMS} fehlt")
    lines = text(folder / SUMS).splitlines()
    wanted = {match[2]: match[1] for match in map(SUM.fullmatch, lines) if match}
    there = set(files(folder)) - {SUMS, DONE}
    if len(wanted) != len(lines) or wanted.keys() - {DONE} != there:
        raise Incomplete(f"{SUMS} nennt nicht genau die Dateien des Auftrags")
    for name in sorted(there):
        with (folder / name).open("rb") as file:
            if hashlib.file_digest(file, "sha256").hexdigest() != wanted[name]:
                raise Incomplete(f"die Prüfsumme von {name} stimmt nicht")


def number(paper, name):
    value, (least, most) = paper.get(name), NUMBERS[name]
    if type(value) is not int or not least <= value <= most:
        raise Refused(f"{name} muss eine ganze Zahl von {least} bis {most} sein")
    return value


def read(folder):
    """Args:
        folder: the copy of an order.

    Returns:
        The order, every value checked.
    """
    check_sums(folder)
    try:
        paper = json.loads(text(folder / PAPER))
    except (OSError, ValueError, RecursionError) as error:
        raise Refused(f"{PAPER} ist nicht lesbar") from error
    page = PAGE.fullmatch(str(paper.get("seite"))) if isinstance(paper, dict) else None
    if not page or not (folder / "quelle" / page[1]).is_file():
        raise Refused("seite nennt keine HTML-Datei in quelle/")
    order = Order(page[1], *(number(paper, name) for name in NUMBERS))
    if not 1 <= order.pictures <= MOST_PICTURES:
        raise Refused(f"es müssen 1 bis {MOST_PICTURES} Bilder sein")
    if order.width % 2 or order.height % 2:
        raise Refused("breite und hoehe müssen gerade Zahlen sein")
    return order
