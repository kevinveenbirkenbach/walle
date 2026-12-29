import json
import secrets
from dataclasses import asdict, dataclass

from ..networks import PRACTICE
from ..problem import Refused
from ..settings import need_owner_key
from .seal import is_sealed, lock_for_owner, sealed_path

LETTER = """walle's wallet, {title}{play}

These words are the money. Whoever has them can take it.

Coin: {coin}
Network: {network}
Words: {words}

What to do with them stands in docs/guide/wallet.md of the walle repository.
"""


@dataclass(frozen=True, repr=False)
class Record:
    """Args:
        coin: bitcoin or handshake.
        network: the network these words are for.
        words: the secret words.
        lock: the password of the wallet file in the box.
        door: the key for the interface of the wallet program.
        first: the first address, built from the words before they went into the vault.
    """

    coin: str
    network: str
    words: str
    lock: str
    door: str
    first: str


class Keys:
    def __init__(self, settings, vault, engine):
        """Args:
            settings: the settings of the wallet.
            vault: the vault of walle.
            engine: the wallet program of this coin.
        """
        self.settings = settings
        self.vault = vault
        self.engine = engine
        self.coin = engine.coin
        self.network = settings.coins[engine.coin].network
        self.name = f"{self.coin}-words"
        self.answer = f"{self.coin}-opened"

    def read(self):
        """Returns:
            The record in the vault, or None when there is none.
        """
        found = self.vault.read(self.name)
        if found is None:
            return None
        record = Record(**json.loads(found))
        if (record.coin, record.network) != (self.coin, self.network.name):
            raise Refused(f"The words in the vault belong to {record.coin} on {record.network}, so I use them for nothing else.")
        return record

    def need(self):
        record = self.read()
        if record is None:
            raise Refused(f"There is no wallet for {self.coin} yet. Run: walle-wallet open {self.coin}")
        return record

    def make(self):
        """Returns:
            The record as the vault gives it back. Words that are there already stay.
        """
        need_owner_key(self.settings.owner_key)
        self.vault.prepare()
        if self.read() is None:
            self.refuse_lost_words()
            words, first = self.engine.invent()
            record = Record(self.coin, self.network.name, words, secrets.token_urlsafe(32), secrets.token_urlsafe(32), first)
            self.vault.add(self.name, json.dumps(asdict(record)))
        record = self.need()
        self.check(record)
        return record

    def refuse_lost_words(self):
        if self.vault.read(self.answer) is not None or sealed_path(self.settings, self.name).exists():
            raise Refused(
                f"The vault has lost the words of {self.coin}, and a sealed copy of them exists. I make no new ones. "
                "The owner has to bring the money home with that copy first: docs/guide/wallet.md."
            )

    def check(self, record):
        if self.engine.first_address(record.words) != record.first:
            raise Refused("The words in the vault build another address than before. I show no address and take no money.")

    def seal(self, record):
        """Args:
            record: the record of this coin.

        Returns:
            The path of the sealed copy.
        """
        play = ", PLAY MONEY" if self.settings.stage == PRACTICE else ""
        letter = LETTER.format(
            title=self.network.title,
            play=play,
            coin=self.coin,
            network=self.network.name,
            words=record.words,
        )
        return lock_for_owner(self.settings, self.name, letter, record.first)

    def is_opened(self, record):
        """Args:
            record: the record of this coin, or None.

        Returns:
            Whether the owner opened the copy of these very words with the key of today.
        """
        found = self.vault.read(self.answer)
        return None not in (record, found) and json.loads(found)["of"] == [self.settings.owner_key, record.first]

    def need_opened(self):
        """Returns:
            The record of this coin.
        """
        record = self.need()
        if not self.is_opened(record):
            raise Refused(
                f"I show no address of {self.coin} yet: the owner has to open the sealed copy once and tell me the first address in it."
            )
        return record

    def opened(self, address, day):
        """Args:
            address: the first address the owner saw on his own computer.
            day: today.
        """
        first = self.need().first
        if not is_sealed(self.settings, self.name, first):
            raise Refused(f"The sealed copy does not fit the key of today. Run: walle-wallet open {self.coin}")
        if not secrets.compare_digest(address.strip().encode(), first.encode()):
            raise Refused("That is not the first address of this wallet. Is it the right copy, the right network and the first line?")
        self.vault.put(self.answer, json.dumps({"day": day, "of": [self.settings.owner_key, first]}))
