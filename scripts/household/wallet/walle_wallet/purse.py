import contextlib

from .engine.electrum import ElectrumEngine
from .engine.hsd import HsdEngine
from .safe.channels import Channels
from .safe.keys import Keys
from .safe.vault import Vault
from .way import find_way

BITCOIN, LIGHTNING, HANDSHAKE = "bitcoin", "lightning", "handshake"
ENGINES = {BITCOIN: ElectrumEngine, HANDSHAKE: HsdEngine}


def words_of(coin):
    """Args:
        coin: bitcoin, lightning or handshake.

    Returns:
        The coin whose words it uses. Lightning lives in the wallet of Bitcoin.
    """
    return BITCOIN if coin == LIGHTNING else coin


class Purse:
    """Args:
        settings: the settings of the wallet.
        say: takes one line for walle.
        came_home: is called when the money of a lost channel is back.
    """

    def __init__(self, settings, say, came_home):
        self.settings = settings
        self.vault = Vault(settings.vault, settings.stage)
        self.engines = {coin: make(settings) for coin, make in ENGINES.items()}
        self.channels = Channels(self, say, came_home)

    def keys(self, coin):
        coin = words_of(coin)
        return Keys(self.settings, self.vault, self.engines[coin])

    @contextlib.contextmanager
    def online(self, coin):
        """Args:
            coin: bitcoin, lightning or handshake.

        Returns:
            A context with the open wallet of this coin.
        """
        way = find_way(self.settings)
        record = self.keys(coin).need_opened()
        if words_of(coin) == BITCOIN:
            with self.channels.online(record, way) as (chain, lightning):
                yield lightning if coin == LIGHTNING else chain
        else:
            with self.engines[coin].online(record, way) as chain:
                yield chain
