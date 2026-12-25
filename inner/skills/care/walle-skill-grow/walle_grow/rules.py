import re
import tomllib
from dataclasses import dataclass

from walle_grow.git import GitError

PLACE = "inner/skills/care/walle-skill-grow/rules.toml"
SHAPE = {
    "workflows": list,
    "folders": list,
    "tests": str,
    "models": list,
    "largest_file": int,
    "most_files": int,
    "skill_name": str,
    "orders": list,
    "protected": dict,
}


class RulesError(Exception):
    pass


@dataclass(frozen=True)
class Rules:
    """Args:
        workflows: workflow files that must be green.
        folders: places a change may touch.
        tests: folder of the tests among them.
        models: names a commit may give.
        largest_file: bytes one file may have.
        most_files: files one pull request may change.
        skill_name: pattern of a skill's name.
        orders: names of pages that programs read as orders, in small letters.
        protected: skill to the other places that belong to it.
    """

    workflows: tuple
    folders: tuple
    tests: str
    models: tuple
    largest_file: int
    most_files: int
    skill_name: re.Pattern
    orders: tuple
    protected: dict


def names(values):
    """Args:
        values: what should be a list of names.

    Returns:
        It as a tuple.

    Raises:
        RulesError: one of them is no name.
    """
    if not isinstance(values, list) or not all(isinstance(each, str) and each for each in values):
        raise RulesError(f"{PLACE}: {values!r} is no list of names")
    return tuple(values)


def read(text):
    """Args:
        text: the rules as TOML.

    Returns:
        The rules.

    Raises:
        RulesError: a rule is missing, unknown or of a wrong kind; half a set of rules protects nobody.
    """
    try:
        values = tomllib.loads(text)
    except tomllib.TOMLDecodeError as error:
        raise RulesError(f"{PLACE}: {error}") from error
    if values.keys() != SHAPE.keys():
        raise RulesError(f"{PLACE}: missing or unknown: {', '.join(sorted(values.keys() ^ SHAPE.keys()))}")
    for key, kind in SHAPE.items():
        if type(values[key]) is not kind or not values[key]:
            raise RulesError(f"{PLACE}: {key} is empty or of a wrong kind")
    try:
        pattern = re.compile(values["skill_name"])
    except re.error as error:
        raise RulesError(f"{PLACE}: skill_name: {error}") from error
    return Rules(
        workflows=names(values["workflows"]),
        folders=names(values["folders"]),
        tests=values["tests"],
        models=names(values["models"]),
        largest_file=values["largest_file"],
        most_files=values["most_files"],
        skill_name=pattern,
        orders=tuple(each.lower() for each in names(values["orders"])),
        protected={skill: names(places) for skill, places in values["protected"].items()},
    )


def rules_of(git, commit):
    """Args:
        git: repository that holds the commit.
        commit: newest commit of the owner's main, the only place rules come from.

    Returns:
        The rules.

    Raises:
        RulesError: there are none.
    """
    try:
        text = git.text("show", f"{commit}:{PLACE}")
    except GitError as error:
        raise RulesError(f"the owner's main holds no {PLACE}") from error
    return read(text)
