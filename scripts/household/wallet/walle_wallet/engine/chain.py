from decimal import Decimal

from ..money import shown
from ..problem import Refused, TooLittle, WrongAddress
from .onchain import OnChain, unsure

SWEEP = "sweep "
PLACES = -8


def satoshi(text):
    return int(Decimal(str(text)).scaleb(8))


def whole(amount):
    return str(Decimal(amount).scaleb(PLACES))


def draft_fee(electrum, lock, address, amount):
    """Args:
        electrum: the running wallet program with the open wallet.
        lock: the password of the wallet file.
        address: where the money would go.
        amount: how much, in satoshi.

    Returns:
        What the network would take for it. Nothing is signed.
    """
    draft = electrum.on("payto", destination=address, amount=whole(amount), unsigned=True, password=lock)
    parts = electrum.call("deserialize", tx=draft)
    return sum(each["value_sats"] for each in parts["inputs"]) - sum(each["value_sats"] for each in parts["outputs"])


class Bitcoin(OnChain):
    """Args:
        electrum: the running wallet program with the open wallet.
        record: the words and passwords of this coin.
    """

    mark = "txid"

    def __init__(self, electrum, record):
        self.electrum = electrum
        self.lock = record.lock
        self.first = record.first

    def balance(self):
        """Returns:
            What is there after a block has confirmed it, and what is still on its way.
        """
        found = self.electrum.on("getbalance")
        return satoshi(found["confirmed"]), satoshi(found["unconfirmed"]) if "unconfirmed" in found else 0

    def new_address(self, shown):
        """Args:
            shown: the addresses somebody got already, the oldest first.

        Returns:
            An address nobody got yet. When all are out, the one that waits longest. None lies beyond the first twenty that are free,
            because a wallet that is built anew from the words looks no further. The very first one is never among them: the owner
            names it to prove that the sealed copy was opened.
        """
        free = [each for each in self.electrum.on("listaddresses", receiving=True, unused=True) if each != self.first]
        return next((each for each in free if each not in shown), None) or min(free, key=shown.index)

    def fee(self, address, amount):
        """Args:
            address: where the money shall go.
            amount: how much, in satoshi.

        Returns:
            What the network takes for this payment.
        """
        if not self.electrum.call("validateaddress", address=address):
            raise WrongAddress("There is a mistake in this address: its check letters do not fit. Nothing was paid.")
        free, waiting = self.balance()
        if free + waiting <= amount:
            raise TooLittle(
                f"There is too little money: {shown('bitcoin', free + waiting)} are there, "
                f"{shown('bitcoin', amount)} and the fee are needed. Nothing was paid."
            )
        return draft_fee(self.electrum, self.lock, address, amount)

    def send(self, payment, keep):
        """Args:
            payment: the payment with its number.
            keep: writes the signed payment down before it goes out, so that a second try sends the very same one.

        Returns:
            The number the network gives the payment.
        """
        signed = payment.signed
        if signed is None:
            signed = self.electrum.on(
                "payto",
                destination=payment.address,
                amount=whole(payment.amount),
                fee=whole(payment.fee),
                password=self.lock,
            )
            keep(signed)
        self.electrum.on("addtransaction", tx=signed)
        try:
            return self.electrum.call("broadcast", tx=signed)
        except Refused:
            raise unsure(payment) from None

    def history(self):
        return self.electrum.on("onchain_history", show_addresses=True)

    def outgoing(self, since):
        """Args:
            since: a time in seconds.

        Returns:
            Each payment that left this wallet since then and that the network knows.
        """
        return [row for row in self.history() if not row["incoming"] and is_known(row) and is_younger(row, since)]

    @staticmethod
    def pays(row, address, amount):
        return any((each["address"], each["value_sat"]) == (address, amount) for each in row["outputs"])

    def incoming(self, confirmations):
        """Args:
            confirmations: after how many blocks money counts as arrived.

        Returns:
            Number and amount of each payment that came from somebody else.
        """
        rows = [row for row in self.history() if row["incoming"] and row["confirmations"] >= confirmations]
        mine = set(self.electrum.on("listaddresses", receiving=True))
        gifts = [row for row in rows if not row["label"].startswith(SWEEP)]
        return [(row["txid"], arrived(row, mine)) for row in gifts if arrived(row, mine)]


def is_known(row):
    return row["height"] >= 0 or row["height"] == -1


def is_younger(row, since):
    return row["timestamp"] is None or row["timestamp"] >= since


def arrived(row, mine):
    return sum(each["value_sat"] for each in row["outputs"] if each["address"] in mine)
