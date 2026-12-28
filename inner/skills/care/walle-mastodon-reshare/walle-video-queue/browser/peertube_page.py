import functools
import importlib
import sys
from pathlib import Path

import page

sys.path.append(str(Path(__file__).resolve().parents[1] / "peertube"))

films = importlib.import_module("films")


def door(js):
    """Args:
        js: the helper of the tool browser_exec, with a page of PeerTube open that is signed in as walle.

    Returns:
        The way to PeerTube through this page, for the functions of films.
    """
    return functools.partial(page.ask, js, films.ORIGIN)


def upload(js, sheet: dict, kept: str, seconds: int) -> list[str]:
    return films.upload(door(js), sheet, kept, seconds)


def schedule(js, uuid: str, moment: str) -> str:
    return films.schedule(door(js), uuid, moment)
