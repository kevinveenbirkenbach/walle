import re
import tomllib
from dataclasses import dataclass, field
from pathlib import Path

from walle_common import Trouble

UNIT = re.compile(r"[A-Za-z0-9@_.:-]+\.(service|socket|timer|path|target)")
CHAT = re.compile(r"[a-z]+:\S+")
PATHS = ("run_dir", "boot_file", "keep_file", "unit_dir")
LISTS = ("devices", "units", "memory_dirs", "tell")
TEXTS = ("keeper", "household", "code_text")


class GuestError(Trouble):
    pass


@dataclass(frozen=True)
class Settings:
    run_dir: Path
    boot_file: Path
    keep_file: Path
    unit_dir: Path
    devices: tuple
    units: tuple
    memory_dirs: tuple
    tell: tuple
    keeper: str
    household: str
    code_text: str
    residents: dict = field(repr=False)
    source: Path

    @property
    def mute(self):
        return self.run_dir / "mute"

    @property
    def state(self):
        return self.run_dir / "state.json"

    @property
    def nodes_file(self):
        return self.keep_file.with_name("devices.json")

    @property
    def later_file(self):
        return self.keep_file.with_name("later.json")

    @property
    def code_file(self):
        return self.keep_file.with_name("code.json")

    @property
    def last_file(self):
        return self.keep_file.with_name("settings.toml")


def texts(values):
    return isinstance(values, list) and all(isinstance(value, str) and value for value in values)


RULES = (
    (PATHS, texts, "must be a path"),
    (LISTS, texts, "must be a list of texts"),
    (TEXTS, texts, "must be a text"),
    (("residents",), texts, "must be a section with one chat per resident"),
    ((*PATHS, *LISTS, *TEXTS, "residents"), lambda values: not any(value.startswith("<set:") for value in values), "still holds its placeholder"),
    ((*PATHS, "devices", "memory_dirs"), lambda values: all(value.startswith("/") for value in values), "must hold full paths"),
    (("units", "keeper"), lambda values: all(map(UNIT.fullmatch, values)), "holds something that is no name of a unit"),
    (("devices",), bool, "needs at least one device file"),
    (("tell",), bool, "needs the program that writes into a chat"),
    (("code_text",), lambda values: "{code}" in values[0], "must hold {code}"),
    (("household",), lambda values: all(map(CHAT.fullmatch, values)), "must be a chat as platform:id"),
    (("residents",), lambda values: values and all(map(CHAT.fullmatch, values)), "needs at least one resident, both sides as platform:id"),
)


def check(name, value, path):
    values = [value] if name in (*PATHS, *TEXTS) else value
    if name == "residents":
        values = [*value, *value.values()] if isinstance(value, dict) else None
    for names, holds, trouble in RULES:
        if name in names and not holds(values):
            raise GuestError(f"The setting {name} in {path} {trouble}.")


def load(path):
    """
    Args:
        path: the TOML file with the settings.

    Returns:
        The checked Settings.

    Raises:
        GuestError: the file or a setting is missing or wrong; the message names it.
    """
    try:
        with open(path, "rb") as source:
            values = tomllib.load(source)
    except OSError as error:
        raise GuestError(f"The config {path} is unreadable: {error.strerror}.") from error
    except ValueError as error:
        raise GuestError(f"The config {path} is no valid TOML: {error}.") from error
    for name in (*PATHS, *LISTS, *TEXTS, "residents"):
        if name not in values:
            raise GuestError(f"The setting {name} is missing in {path}.")
        check(name, values[name], path)
    own = list(values["residents"].values())
    if len({*own, values["household"]}) <= len(own):
        raise GuestError(f"Two residents in {path} share a chat, or one has the chat of the household.")
    paths, lists = (Path(values[name]) for name in PATHS), (tuple(values[name]) for name in LISTS)
    return Settings(*paths, *lists, *(values[name] for name in TEXTS), values["residents"], Path(path))
