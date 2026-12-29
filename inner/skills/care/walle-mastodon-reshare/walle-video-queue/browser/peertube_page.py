import functools
import importlib
import sys
from pathlib import Path

import page

sys.path += [str(Path(__file__).resolve().parents[1] / folder) for folder in ("peertube", "scripts")]

films = importlib.import_module("films")
boards = importlib.import_module("board")


def door(js):
    """Args:
        js: the helper of the tool browser_exec, with a page of PeerTube open that is signed in as walle.

    Returns:
        The way to PeerTube through this page, for the functions of films.
    """
    return functools.partial(page.ask, js, films.ORIGIN)


def upload(js, sheet: dict, kept: str, seconds: int) -> list[str]:
    ask, memory = door(js), Path(kept)
    with boards.held(memory.parents[1], memory.stem, sheet["fields"]["name"]):
        films.resume(ask, sheet, kept)
    return films.upload(ask, sheet, kept, seconds)


def schedule(js, uuid: str, moment: str) -> str:
    return films.schedule(door(js), uuid, moment)
