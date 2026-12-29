import tomllib
from dataclasses import dataclass
from pathlib import Path

NAMES = {"account", "inventory", "forks", "words"}


class Mistake(Exception):
    pass


@dataclass(frozen=True)
class Settings:
    folder: Path
    account: str
    inventory: Path
    forks: Path
    words: Path

    @property
    def files(self):
        return (self.inventory, self.forks)

    @property
    def stop(self):
        return self.folder / "stop"


def whole(path):
    """
    Args:
        path: A file this program reads.

    Returns:
        Its text, when nothing emptied it, cut into a letter or filled it with zeros.
    """
    try:
        text = path.read_bytes().decode("utf-8")
    except UnicodeDecodeError as error:
        raise Mistake(f"{path} is damaged") from error
    if not text.strip() or "\0" in text:
        raise Mistake(f"{path} is empty or damaged")
    return text


def load(folder):
    """
    Args:
        folder: The folder of this program at home; settings.toml lies in it.

    Returns:
        The settings, with every path counted from that folder.
    """
    path = folder / "settings.toml"
    if not path.is_file():
        raise Mistake(f"{path} is missing, see the skill walle-upstream-send")
    try:
        found = tomllib.loads(whole(path))
    except tomllib.TOMLDecodeError as error:
        raise Mistake(f"{path} is damaged: {error}") from error
    if found.keys() != NAMES:
        raise Mistake(f"{path} has to name exactly {', '.join(sorted(NAMES))}")
    paths = {name: (folder / Path(found[name]).expanduser()) for name in NAMES - {"account"}}
    return Settings(folder=folder, account=found["account"], **paths)
