import contextlib
import json

from .store import read_json, write_json

COUNTER = "lightning-turn"


class Turn:
    """Args:
        vault: the vault. It lies outside the box and does not go back in time with it.
        path: the file in the box that holds the same number.
    """

    def __init__(self, vault, path):
        self.vault = vault
        self.path = path

    def number(self):
        """Returns:
            How often the wallet ran with a channel, as the vault says, or the box when the vault lost it. None before the first channel.
        """
        found = self.vault.read(COUNTER)
        if found is not None:
            return json.loads(found)
        here = read_json(self.path)
        return None if here is None else here["number"]

    def is_fresh(self, number):
        """Args:
            number: the number in the vault.

        Returns:
            Whether the box saw the end of the last run. An old copy of the box did not, and a cut-off run did not either.
            Without a number in the vault nobody knows it.
        """
        return self.vault.read(COUNTER) is not None and read_json(self.path) == {"number": number, "ended": True}

    def begin_use(self):
        if self.number() is None:
            write_json(self.path, {"number": 0, "ended": True})
            self.vault.put(COUNTER, json.dumps(0))

    @contextlib.contextmanager
    def counted(self, number, ended_well):
        """Args:
            number: the number in the vault, or None before the first channel.
            ended_well: a function that says whether the wallet program ended by itself.

        Returns:
            A context for one run of the wallet program. The vault counts first, the box follows after the program ended.
        """
        if number is None:
            yield
            return
        self.vault.put(COUNTER, json.dumps(number + 1))
        write_json(self.path, {"number": number + 1, "ended": False})
        try:
            yield
        finally:
            write_json(self.path, {"number": number + 1, "ended": ended_well()})
