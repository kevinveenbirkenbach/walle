import contextlib
import time

from .money import shown
from .networks import REAL
from .problem import NoWay, Refused
from .purse import BITCOIN, LIGHTNING, Purse
from .safe.vault import Vault
from .talk.book import Book
from .talk.pay import Payments
from .talk.receive import Receiving
from .talk.report import Report
from .talk.steps import RECOVERY, Steps, missing, need_practice

OPENED = "The wallet for {coin} is open. From now on I show addresses: walle-wallet address {coin}"
CHANNEL = "I put {amount} into the Lightning channel {name}. The fee was about {fee}."
FETCH = "The backup of the channel is in the vault, and a sealed copy waits for the owner. It arrives with: make wallet-copies"
NEXT = """The words for {coin} are in the vault, and the sealed copy for the owner is ready: {path}
The owner has to open it once on his own computer and tell the first address of the wallet he builds from it.
The guide docs/guide/wallet.md says how. Then run: walle-wallet opened {coin} <address>"""


class Commands:
    """Args:
        settings: the settings of the wallet.
        say: takes one line for walle.
    """

    def __init__(self, settings, say):
        self.settings = settings
        self.say = say
        self.book = Book(settings.state / "book.json")
        self.report = Report(settings, self.book)
        self.purse = Purse(settings, say, self.came_home)
        self.steps = Steps(settings, self.purse.vault)
        self.payments = Payments(self.purse, self.book, self.report, self.steps)
        self.receiving = Receiving(self.purse, self.book, self.report, self.steps)

    def came_home(self):
        self.steps.note(LIGHTNING, RECOVERY)

    def open(self, coin):
        if self.settings.stage == REAL:
            need_practice(self.practice())
        else:
            self.need_no_real_words()
        keys = self.purse.keys(coin)
        record = keys.make()
        path = keys.seal(record)
        if coin == BITCOIN:
            self.purse.channels.keep({})
        self.say(OPENED.format(coin=coin) if keys.is_opened(record) else NEXT.format(coin=coin, path=path))

    def need_no_real_words(self):
        real = Vault(self.settings.vault, REAL)
        real.prepare()
        if any(real.read(f"{coin}-words") is not None for coin in self.purse.engines):
            raise Refused("There is a wallet with real money, so I do not go back to play money. Run make wallet-real.")

    def opened(self, coin, address):
        keys = self.purse.keys(coin)
        keys.opened(address, time.strftime("%Y-%m-%d"))
        self.book.begin(coin)
        if coin == BITCOIN:
            self.book.begin(LIGHTNING)
        self.book.save()
        self.steps.note(coin, RECOVERY)
        self.say(OPENED.format(coin=coin))

    def practice(self):
        return Vault(self.settings.vault, "practice")

    def ready(self):
        lines = missing(self.practice(), time.time())
        if lines:
            raise Refused("\n".join(["Real money has to wait:", *lines]))
        self.say("The practice is complete. Real money may come: make wallet-real")

    def look(self):
        for coin in self.coins():
            self.say(self.receiving.look(coin))

    def coins(self):
        """Returns:
            Each coin the owner has opened the sealed copy for.
        """
        keys = {coin: self.purse.keys(coin) for coin in self.purse.engines}
        found = [coin for coin, each in keys.items() if each.is_opened(each.read())]
        if not found:
            raise Refused("No wallet is open yet. Run: walle-wallet open bitcoin")
        return [*found, LIGHTNING] if self.purse.channels.turn.number() is not None else found

    def address(self, coin):
        self.say(self.receiving.address(coin))

    def ask(self, amount, purpose):
        self.say(self.receiving.ask(amount, purpose, self.say))

    def pay(self, order):
        """Args:
            order: coin, address, amount, purpose, asked_by and second.
        """
        draft = self.payments.draft(order.coin, order.address, order.amount, order)
        self.say(self.payments.prepare(draft, order.second))

    def send(self, number):
        self.say(self.payments.send(number))

    def channel_open(self, order):
        """Args:
            order: node, amount, asked_by and second.
        """
        name, amount, fee = self.purse.channels.open(self.purse, order)
        line = CHANNEL.format(name=name, amount=shown(LIGHTNING, amount), fee=shown(LIGHTNING, fee))
        self.report.tell(f"{line} {FETCH}")
        self.say(f"{line} After some blocks walle can pay over it. {FETCH}")

    def channel_close(self, name):
        with self.purse.online(LIGHTNING) as lightning:
            points = [row["channel_point"] for row in lightning.channels() if row["channel_point"].startswith(name)]
            if len(points) != 1:
                raise Refused(f"I know no open channel {name[:8]}.")
            lightning.close(points[0])
        self.say(f"Both sides close the channel {name[:8]}. The money comes back to the normal wallet.")

    def channel_look(self):
        with self.purse.online(LIGHTNING) as lightning:
            rows = lightning.channels()
        self.say("\n".join(f"{row['channel_point'][:8]}: {row['state']}, {row['local_balance']} satoshi are walle's" for row in rows))

    def after(self, coin, refused):
        """Args:
            coin: the coin of this command, or None.
            refused: the Refused that ended it, or None.
        """
        wallets = [each for each in self.purse.engines if each in self.book.pages["gifts"]] if isinstance(refused, NoWay) else []
        if refused is not None and refused.step:
            for each in [coin] if coin else wallets:
                self.steps.note(each, refused.step)
        if self.settings.shared.is_dir():
            self.report.write_page()
        self.report.deliver()
        with contextlib.suppress(Refused):
            self.steps.keep()
