import subprocess
from pathlib import Path

from ..problem import Refused
from ..settings import need_owner_key
from .store import read_json, write_json, write_whole

LIMIT = 60


def lock_for_owner(settings, name, text, about):
    """Args:
        settings: the settings of the wallet.
        name: the name of the file without its end.
        text: what only the owner may read. It goes through a pipe.
        about: what tells this copy from another one of the same name, such as its first address. It is no secret.

    Returns:
        The path of the sealed copy. One that is there stays, as long as it is about the same and locked for the key of today.
    """
    need_owner_key(settings.owner_key)
    if is_sealed(settings, name, about):
        return sealed_path(settings, name)
    if not settings.shared.is_dir():
        raise Refused(f"The folder {settings.shared} that you share with the owner is missing.")
    command = ["age", "--encrypt", "--armor", "--recipient", settings.owner_key]
    done = subprocess.run(command, input=text.encode(), capture_output=True, timeout=LIMIT, check=False)
    if done.returncode != 0 or not done.stdout.startswith(b"-----BEGIN AGE ENCRYPTED FILE-----"):
        raise Refused("The copy could not be locked for the owner. The line with age1 may have a mistake in it.")
    path = sealed_path(settings, name)
    write_whole(path, done.stdout, 0o644)
    write_json(notes_of(settings), notes(settings) | {name: [settings.owner_key, about]})
    return path


def notes_of(settings):
    return settings.state / "sealed.json"


def notes(settings):
    return read_json(notes_of(settings)) or {}


def is_sealed(settings, name, about):
    """Args:
        settings: the settings of the wallet.
        name: the name of the file without its end.
        about: what the copy has to be about.

    Returns:
        Whether the copy lies there and opens with the key the owner names today.
    """
    kept = notes(settings)
    return sealed_path(settings, name).exists() and name in kept and kept[name] == [settings.owner_key, about]


def sealed_path(settings, name):
    return Path(settings.shared, f"walle-wallet-{settings.stage}-{name}.age")
