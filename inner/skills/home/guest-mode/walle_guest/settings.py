import re
import tomllib
from dataclasses import dataclass, field
from pathlib import Path

UNIT = re.compile(r"[A-Za-z0-9@_.:-]+\.(service|socket|timer|path|target)")
RESIDENT = re.compile(r"[a-z]+:\S+")
PATHS = ("run_dir", "boot_file", "keep_file", "unit_dir")
LISTS = ("devices", "units", "memory_dirs", "residents")


class GuestError(Exception):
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
    residents: tuple = field(repr=False)

    @property
    def mute(self):
        return self.run_dir / "mute"

    @property
    def state(self):
        return self.run_dir / "state.json"


def texts(values):
    return isinstance(values, list) and all(isinstance(value, str) and value for value in values)


RULES = (
    (PATHS, texts, "must be a path"),
    (LISTS, texts, "must be a list of texts"),
    ((*PATHS, *LISTS), lambda values: not any(value.startswith("<set:") for value in values), "still holds its placeholder"),
    ((*PATHS, "devices", "memory_dirs"), lambda values: all(value.startswith("/") for value in values), "must hold full paths"),
    (("units",), lambda values: all(map(UNIT.fullmatch, values)), "holds something that is no name of a unit"),
    (("devices",), bool, "needs at least one device file"),
    (("residents",), lambda values: values and all(map(RESIDENT.fullmatch, values)), "needs at least one chat id as platform:id"),
)


def check(name, value, path):
    values = [value] if name in PATHS else value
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
        raise GuestError(f"The config {path} cannot be read: {error.strerror}.") from error
    except ValueError as error:
        raise GuestError(f"The config {path} is no valid TOML: {error}.") from error
    for name in (*PATHS, *LISTS):
        if name not in values:
            raise GuestError(f"The setting {name} is missing in {path}.")
        check(name, values[name], path)
    return Settings(*(Path(values[name]) for name in PATHS), *(tuple(values[name]) for name in LISTS))
