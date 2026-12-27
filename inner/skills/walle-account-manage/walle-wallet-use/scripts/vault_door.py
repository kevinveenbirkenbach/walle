import importlib.util
import json
import os
import sys

STORE = "infinito_credential_store"
CONTROL, OPEN = "Wallet/door", "open"
WORDS = "-words"
LOOKS = 3
ACTOR = "wallet"


class Closed(Exception):
    pass


def load_store(path):
    """Args:
        path: credential_store.py of the vault plugin of Hermes.

    Returns:
        The loaded module.
    """
    spec = importlib.util.spec_from_file_location(STORE, path)
    module = importlib.util.module_from_spec(spec)
    sys.modules[STORE] = module
    spec.loader.exec_module(module)
    return module


class Door:
    def __init__(self, vault, trouble):
        """Args:
            vault: the Vault of the plugin.
            trouble: its error. It means a missing entry or a vault that does not answer.
        """
        self.vault = vault
        self.trouble = trouble

    def try_once(self, entry):
        try:
            return self.vault.secret(entry)
        except self.trouble:
            return None

    def read(self, entry):
        """Args:
            entry: the name of an entry.

        Returns:
            Its value. None only when the entry is missing while another one can be read, several times in a row.

        Raises:
            Closed: the vault does not answer, so nobody knows whether the entry is there.
        """
        for _ in range(LOOKS):
            found = self.try_once(entry)
            if found:
                return found
            if self.try_once(CONTROL) != OPEN:
                raise Closed("the vault does not answer")
        return None

    def prepare(self):
        if self.try_once(CONTROL) != OPEN:
            self.write(CONTROL, OPEN)

    def add(self, entry, value):
        if self.read(entry) is not None:
            raise Closed("this entry is there already, and it is never replaced")
        self.write(entry, value)

    def put(self, entry, value):
        if entry.endswith(WORDS):
            raise Closed("words are never replaced")
        self.write(entry, value)

    def write(self, entry, value):
        try:
            self.vault.set_secrets(ACTOR, {entry: value})
        except self.trouble:
            raise Closed("the vault takes nothing in") from None
        if not any(self.try_once(entry) == value for _ in range(LOOKS)):
            raise Closed("the vault does not give back what it took")


def answer(door, request):
    match request:
        case {"do": "prepare"}:
            return door.prepare() or {}
        case {"do": "read", "entry": entry}:
            return {"value": door.read(entry)}
        case {"do": "add", "entry": entry, "value": value}:
            return door.add(entry, value) or {}
        case {"do": "put", "entry": entry, "value": value}:
            return door.put(entry, value) or {}
        case _:
            raise Closed("the door does not know this wish")


def main(path):
    """Args:
        path: credential_store.py of the vault plugin. The wish comes as JSON through stdin.
    """
    store = load_store(path)
    settings = store.Settings({key: value for key, value in os.environ.items() if key.startswith("HERMES_VAULT_")})
    try:
        said = answer(Door(store.Vault(settings), store.VaultError), json.load(sys.stdin))
    except Closed as closed:
        said = {"error": str(closed)}
    json.dump(said, sys.stdout)


if __name__ == "__main__":
    main(*sys.argv[1:])
