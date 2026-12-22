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


def check(name, value, path):
    texts = [value] if name in PATHS else value
    if not isinstance(texts, list) or not all(isinstance(text, str) and text for text in texts):
        raise GuestError(f"The setting {name} in {path} must be {'a path' if name in PATHS else 'a list of texts'}.")
    if any(text.startswith("<set:") for text in texts):
        raise GuestError(f"The setting {name} in {path} still holds its placeholder.")
    if name in (*PATHS, "devices", "memory_dirs") and not all(text.startswith("/") for text in texts):
        raise GuestError(f"The setting {name} in {path} must hold full paths.")
    if name == "units" and not all(UNIT.fullmatch(text) for text in texts):
        raise GuestError(f"The setting units in {path} holds something that is no name of a unit.")
    if name == "residents" and not (texts and all(RESIDENT.fullmatch(text) for text in texts)):
        raise GuestError(f"The setting residents in {path} needs at least one chat id as platform:id.")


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
