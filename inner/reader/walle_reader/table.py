import re
import tomllib
from dataclasses import dataclass, fields
from pathlib import Path

HERE = Path(__file__).resolve().parent.parent
GATEWAY, CODEX = "gateway", "openai-codex"
WAYS = (GATEWAY, CODEX)
KINDS = {"bool": bool, "int": int, "str": str, "tuple": list}


class SettingsError(Exception):
    pass


class Waits(Exception):
    pass


@dataclass(frozen=True)
class Model:
    """Args:
        name: what the line "Model: ..." of a commit says.
        maker: who made it.
        way: one of WAYS.
        call: its name on that way.
        answers: pattern of the name the gateway gives back for it.
        quota: what is already paid for it.
    """

    name: str
    maker: str
    way: str
    call: str
    answers: str
    quota: str


@dataclass(frozen=True)
class Settings:
    """Args:
        on: whether the owner lets it read; without it every change waits.
        store: folder for every answer.
        address: file in it with the address of the gateway.
        header: file in it with the key of the gateway.
        seconds: so long a model may think.
        largest_question: bytes one question may have.
        longest_answer: tokens one answer may have.
        most_a_day: questions of one day.
        repairs: so often a change may come back mended.
        hours_waiting: a change nobody asked about for so long is no longer reported.
        rules: files in which a project tells what it expects.
    """

    on: bool
    store: str
    address: str
    header: str
    seconds: int
    largest_question: int
    longest_answer: int
    most_a_day: int
    repairs: int
    hours_waiting: int
    rules: tuple


@dataclass(frozen=True)
class Tables:
    """Args:
        models: every model of the table, in its order.
        settings: the settings.
    """

    models: tuple
    settings: Settings


def shaped(kind, values, where):
    """Args:
        kind: Model or Settings.
        values: what the file says.
        where: names the file and the row.

    Returns:
        The values as that kind.

    Raises:
        SettingsError: one is missing, unknown, empty or of another type.
    """
    known = {each.name: KINDS[each.type.__name__] for each in fields(kind)}
    if strange := known.keys() ^ values.keys():
        raise SettingsError(f"{where}: missing or unknown: {', '.join(sorted(strange))}")
    for name, wanted in known.items():
        if type(values[name]) is not wanted or not (values[name] or wanted is bool):
            raise SettingsError(f"{where}: {name} is empty or of a wrong type")
    return kind(**{name: tuple(value) if isinstance(value, list) else value for name, value in values.items()})


def parsed(path):
    """Args:
        path: a TOML file.

    Returns:
        Its content.

    Raises:
        SettingsError: it is missing or broken.
    """
    try:
        return tomllib.loads(path.read_text(encoding="utf-8"))
    except (OSError, UnicodeDecodeError, tomllib.TOMLDecodeError) as error:
        raise SettingsError(f"{path.name}: {error}") from error


def models(folder):
    """Args:
        folder: holds models.toml.

    Returns:
        Every model of the table, in its order.

    Raises:
        SettingsError: a row is wrong, or a name stands there twice.
    """
    values = parsed(folder / "models.toml")
    if values.keys() != {"model"} or not isinstance(values["model"], list):
        raise SettingsError("models.toml: it must hold rows [[model]] and nothing else")
    found = [shaped(Model, row, f"models.toml, row {number}") for number, row in enumerate(values["model"], 1)]
    if len({each.name for each in found}) != len(found):
        raise SettingsError("models.toml: a name stands there twice")
    for each in found:
        if each.way not in WAYS:
            raise SettingsError(f"models.toml: {each.name}: the way {each.way} does not exist")
        try:
            re.compile(each.answers)
        except re.error as error:
            raise SettingsError(f"models.toml: {each.name}: answers: {error}") from error
    return tuple(found)


def load(folder):
    """Args:
        folder: holds models.toml and settings.toml.

    Returns:
        Both.

    Raises:
        SettingsError: something in them is missing or wrong.
    """
    settings = shaped(Settings, parsed(folder / "settings.toml"), "settings.toml")
    return Tables(models(folder), settings)


def readers(known, writers):
    """Args:
        known: every model of the table.
        writers: names of the models that wrote the change.

    Returns:
        The models of other makers, in the order of the table.

    Raises:
        Waits: the maker of a writer is unknown, or no other maker is there.
    """
    makers = {each.name: each.maker for each in known}
    if strange := sorted(set(writers) - makers.keys()):
        raise Waits(f"Nobody knows who made the AI that wrote it: {strange[0]}.")
    own = {makers[name] for name in writers}
    others = [each for each in known if each.maker not in own]
    if not others:
        raise Waits("No AI of another maker is in the table of readers.")
    return others
