import json
import re
from dataclasses import dataclass
from pathlib import Path

from .money import shown, smallest
from .networks import PRACTICE, REAL, network
from .problem import Refused

OWNER_KEY = re.compile(r"age1[02-9ac-hj-np-z]{58}")
SECRET_KEY = "AGE-SECRET-KEY-"
SELF = "walle"
SMALLEST_CHANNEL = 200000
FIELDS = {
    "stage",
    "state",
    "run",
    "account",
    "owner_key",
    "owners",
    "shared",
    "tell",
    "vault",
    "tor",
    "vpn_mark",
    "bitcoin",
    "lightning_most",
    "handshake",
}


@dataclass(frozen=True)
class Coin:
    """Args:
        network: the network of the wallet.
        server: host and port of the server or node, or None when the wallet program picks one of its own list.
        confirmations: after how many blocks money counts as arrived.
        a_day: the most that may leave in 24 hours, in the smallest unit.
    """

    network: object
    server: str | None
    confirmations: int
    a_day: int


@dataclass(frozen=True)
class Settings:
    """Args:
        stage: practice or real.
        state: the folder that stays.
        run: a folder in the memory, empty after each restart.
        account: the user that runs the wallet programs.
        owner_key: the public key of the owner, or an empty text.
        owners: the accounts of the owner, such as matrix:@name:example.org.
        shared: the folder walle shares with the owner.
        tell: the command that takes one line for the owner through stdin.
        vault: the command that opens the door to the vault.
        tor: host and port of Tor, or None.
        vpn_mark: the file that is fresh while the VPN runs.
        coins: the settings of each coin.
        lightning_most: the highest sum in channels, as text.
    """

    stage: str
    state: Path
    run: Path
    account: str
    owner_key: str
    owners: tuple
    shared: Path
    tell: tuple
    vault: tuple
    tor: str | None
    vpn_mark: Path
    coins: dict
    lightning_most: str

    def need_asker(self, who):
        """Args:
            who: walle, or the account that asked for a payment.
        """
        if who != SELF and who not in self.owners:
            raise Refused(f"Only walle himself or his owner can ask for a payment, not {who[:80]}. Nothing was paid.")


def coin_of(name, stage, found):
    if set(found) != {"network", "server", "confirmations", "a_day"}:
        raise Refused(f"The settings of {name} need network, server, confirmations and a_day, and nothing else.")
    return Coin(network(name, found["network"], stage), found["server"], int(found["confirmations"]), smallest(name, found["a_day"]))


def load(path):
    """Args:
        path: the settings file.

    Returns:
        The settings. A missing or an unknown field is an error.
    """
    try:
        found = json.loads(Path(path).read_text(encoding="utf-8"))
    except (OSError, ValueError):
        raise Refused(f"The settings in {path} are missing or damaged. Run make wallet-test again, or make wallet-real when there is real money already.") from None
    if set(found) != FIELDS:
        raise Refused(f"The settings in {path} do not fit: {', '.join(sorted(set(found) ^ FIELDS))}.")
    if found["stage"] not in {PRACTICE, REAL}:
        raise Refused(f"The settings know no stage '{found['stage']}'.")
    if smallest("lightning", found["lightning_most"]) < SMALLEST_CHANNEL:
        raise Refused(f"WALLET_LIGHTNING_MOST is too small: Electrum opens no channel below {shown('lightning', SMALLEST_CHANNEL)}.")
    return Settings(
        stage=found["stage"],
        state=Path(found["state"]),
        run=Path(found["run"]),
        account=found["account"],
        owner_key=found["owner_key"],
        owners=tuple(found["owners"]),
        shared=Path(found["shared"]),
        tell=tuple(found["tell"]),
        vault=tuple(found["vault"]),
        tor=found["tor"],
        vpn_mark=Path(found["vpn_mark"]),
        coins={name: coin_of(name, found["stage"], found[name]) for name in ("bitcoin", "handshake")},
        lightning_most=found["lightning_most"],
    )


def need_owner_key(key):
    """Args:
        key: what the settings hold as the public key of the owner.
    """
    if key.startswith(SECRET_KEY):
        raise Refused("This is the secret part of the key. Throw this key away, make a new one, and give me only the line with age1.")
    if not OWNER_KEY.fullmatch(key):
        raise Refused("The public key of the owner is missing, so I make no wallet. Make a key with age-keygen and name its line with age1.")
