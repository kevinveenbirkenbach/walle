from __future__ import annotations

import json
import os
import sys
from pathlib import Path


def holds(data: Path, steps: tuple[str, ...]) -> bool:
    """Args:
        data: walle's data.
        steps: a way below it.

    Returns:
        Whether something is there. A link on the way counts, because it may lead somewhere for walle only.
    """
    place = data
    for step in steps:
        place /= step
        if place.is_symlink():
            return True
    return place.exists()


def is_lost(link: Path) -> bool:
    """Args:
        link: a link in the folder of all persons.

    Returns:
        Whether it leads nowhere, here and for walle, who has the same data below another folder.
    """
    data, target = link.parents[1], link.readlink()
    if link.exists():
        return False
    if not target.is_absolute():
        return not holds(link.parent, target.parts)
    steps = target.parts[1:]
    return not any(holds(data, steps[start:]) for start in range(len(steps)))


def look(people: Path) -> list[tuple[str, str, bool]]:
    """Args:
        people: the folder with one folder per person.

    Returns:
        Every link in it: its name, where it leads, and whether nothing is there.
    """
    if people.is_symlink() or not people.is_dir():
        return []
    links = sorted(path for path in people.iterdir() if path.is_symlink())
    return [(path.name, os.readlink(path), is_lost(path)) for path in links]


def empty(people: Path, names: list[str]) -> list[tuple[str, str, bool]]:
    """Args:
        people: the folder with one folder per person.
        names: the links that give way to an empty folder of the same owner. One that leads to something stays.

    Returns:
        The links that are left.
    """
    for name, _, leads_nowhere in look(people):
        if name in names and leads_nowhere:
            path = people / name
            owner = path.lstat()
            path.unlink()
            path.mkdir(mode=0o700)
            os.chown(path, owner.st_uid, owner.st_gid)
    return look(people)


def main(folder: str, step: str, *names: str) -> None:
    people = Path(folder)
    print(json.dumps(empty(people, list(names)) if step == "empty" else look(people)))


if __name__ == "__main__":
    main(*sys.argv[1:])
