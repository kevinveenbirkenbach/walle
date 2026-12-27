from ..money import shown
from ..problem import Refused, TooLittle, WrongAddress
from .onchain import OnChain, unsure

PAGE = 100
GAP = 20


class Handshake(OnChain):
    """Args:
        hsd: the running wallet program.
        record: the words and passwords of this coin.
        name: the name of the wallet in it.
    """

    mark = "hash"

    def __init__(self, hsd, record, name):
        self.hsd = hsd
        self.lock = record.lock
        self.name = name

    def on(self, verb, path, **body):
        return self.hsd.wallet(verb, f"wallet/{self.name}/{path}", **body)

    def balance(self):
        """Returns:
            What is there after a block has confirmed it, and what is still on its way.
        """
        found = self.on("GET", "balance")
        free = min(found["confirmed"], found["unconfirmed"])
        return free, found["unconfirmed"] - free

    def new_address(self, given):
        """Args:
            given: the addresses somebody got already, the oldest first.

        Returns:
            A new address. When twenty are out that nobody paid to, the one of them that waits longest, because a wallet that is
            built anew from the words looks only a certain way ahead.
        """
        paid = {each["address"] for row in self.history() for each in row["outputs"] if each["path"]}
        waiting = [each for each in given if each not in paid]
        if len(waiting) >= GAP:
            return waiting[0]
        return self.on("POST", "address", account="default")["address"]

    def fee(self, address, amount):
        """Args:
            address: where the money shall go.
            amount: how much, in the smallest unit.

        Returns:
            What the network takes for this payment.
        """
        if not self.hsd.is_good(address):
            raise WrongAddress("There is a mistake in this address: its check letters do not fit. Nothing was paid.")
        free, _ = self.balance()
        if free <= amount:
            raise TooLittle(
                f"There is too little money: {shown('handshake', free)} are there, "
                f"{shown('handshake', amount)} and the fee are needed. Nothing was paid."
            )
        draft = self.on("POST", "create", passphrase=self.lock, sign=False, outputs=[{"address": address, "value": amount}])
        return draft["fee"]

    def send(self, payment, _keep):
        """Args:
            payment: the payment with its number.

        Returns:
            The number the network gives the payment. The wallet writes it down before it goes out.
        """
        wanted = [{"address": payment.address, "value": payment.amount}]
        try:
            sent = self.on("POST", "send", passphrase=self.lock, hardFee=payment.fee, outputs=wanted)
        except Refused:
            raise unsure(payment) from None
        self.deliver(sent, payment)
        return sent["hash"]

    def deliver(self, row, payment):
        """Args:
            row: a payment in the wallet that no block holds yet. It counts as sent only when another node fetched it.
            payment: the same payment in the book.
        """
        try:
            fetched = self.hsd.hand_over(row["tx"])
        except Refused:
            fetched = False
        if not fetched:
            raise unsure(payment)

    def history(self):
        """Returns:
            Each payment of this wallet, the oldest first.
        """
        rows, after = [], ""
        while True:
            page = self.on("GET", f"tx/history?limit={PAGE}{after}")
            rows += page
            if len(page) < PAGE:
                return rows
            after = f"&after={page[-1]['hash']}"

    def outgoing(self, since):
        return [row for row in self.history() if is_mine(row["inputs"]) and row["mtime"] >= since]

    @staticmethod
    def pays(row, address, amount):
        return any((each["address"], each["value"]) == (address, amount) for each in row["outputs"])

    def follow(self, row, payment):
        if not row["confirmations"]:
            self.deliver(row, payment)

    def incoming(self, confirmations):
        """Args:
            confirmations: after how many blocks money counts as arrived.

        Returns:
            Number and amount of each payment that came from somebody else.
        """
        gifts = [row for row in self.history() if not is_mine(row["inputs"]) and row["confirmations"] >= confirmations]
        return [(row["hash"], sum(each["value"] for each in row["outputs"] if each["path"])) for row in gifts]


def is_mine(parts):
    return any(each["path"] for each in parts)
