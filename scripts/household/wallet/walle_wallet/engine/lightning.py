from ..money import shown
from ..problem import NotReached, Refused, TooLittle, Unsure
from .chain import draft_fee, whole
from .child import wait_until
from .invoice import read_invoice

DONE = {"CLOSED", "REDEEMED"}
FEE_PART = 10
PARTNER_WITHIN = 60
SETTLED_WITHIN = 10
HIGH_FEE = "The network takes {fee} for it, and that is more than one tenth. I open no channel."
NO_PARTNER = "The other side of the channel does not answer. Nothing was paid. Try it again later."
ON_ITS_WAY = "Payment {number} is still on its way. Send the same number again later: it pays at most once."
MSAT = 1000


class Lightning:
    """Args:
        electrum: the running wallet program with the open wallet.
        record: the words and passwords of this coin.
    """

    def __init__(self, electrum, record):
        self.electrum = electrum
        self.lock = record.lock

    def channels(self):
        """Returns:
            The channels that still hold money.
        """
        return [row for row in self.electrum.on("list_channels") if row["state"] not in DONE]

    def states(self):
        """Returns:
            The state of each channel by its name: first the real ones, then those of which only the backup is left.
        """
        live = {row["channel_point"]: row["state"] for row in self.electrum.on("list_channels")}
        lost = {row["channel_point"]: row["state"] for row in self.electrum.on("list_channel_backups")}
        return live, lost

    def open(self, node, amount):
        """Args:
            node: key, host and port of the other side, such as 02ab...@host:9735.
            amount: how much goes into the channel, in satoshi.

        Returns:
            The name of the channel.
        """
        return self.electrum.on("open_channel", connection_string=node, amount=whole(amount), password=self.lock)

    def knows(self, node):
        """Args:
            node: key, host and port of the other side.

        Returns:
            Whether a channel with this key is there already.
        """
        return node.partition("@")[0].lower() in {row["remote_pubkey"] for row in self.channels()}

    def opening_fee(self, amount):
        """Args:
            amount: how much goes into a channel, in satoshi.

        Returns:
            What the network takes for a payment of this size, and about the same for the opening.
        """
        fee = draft_fee(self.electrum, self.lock, self.electrum.on("listaddresses", receiving=True)[0], amount)
        if fee * FEE_PART > amount:
            raise Refused(HIGH_FEE.format(fee=shown("lightning", fee)))
        return fee

    def backup(self, point):
        return self.electrum.on("export_channel_backup", channel_point=point, password=self.lock)

    def put_back(self, backup):
        self.electrum.on("import_channel_backup", encrypted=backup)

    def is_settled(self, point):
        """Args:
            point: a closed channel whose backup was just put back.

        Returns:
            Whether all its money came home many blocks ago. Electrum then takes the backup away again by itself.
        """
        try:
            wait_until(lambda: point not in self.states()[1], SETTLED_WITHIN, "")
        except NotReached:
            return False
        return True

    def ask_to_close(self, point):
        """Args:
            point: a channel of which only the backup is left. The other side closes it with its own state.

        Returns:
            Whether the other side heard it.
        """
        try:
            self.electrum.on("request_force_close", channel_point=point, password=self.lock)
        except Refused:
            return False
        return True

    def close(self, point):
        """Args:
            point: an open channel. Both sides close it together, never one side alone.
        """
        self.wait_for_partner()
        try:
            self.electrum.on("close_channel", channel_point=point, password=self.lock)
        except Refused:
            raise NotReached("The other side does not answer, and I never close a channel alone. Try it again later.") from None

    def is_spent(self, point):
        """Args:
            point: the name of a channel.

        Returns:
            Whether the money has left the channel, as the server says.
        """
        number, _, place = point.partition(":")
        funding = self.electrum.call("deserialize", tx=self.electrum.on("gettransaction", txid=number))
        address = funding["outputs"][int(place)]["address"]
        return len(self.electrum.call("getaddresshistory", address=address)) > 1

    def fee(self, invoice, amount):
        """Args:
            invoice: what the receiver wants.
            amount: what the order says, in satoshi.

        Returns:
            What the way through the network may cost at most.
        """
        wanted = read_invoice(invoice)[0]
        if wanted != amount * MSAT:
            raise Refused(f"The invoice wants {wanted / MSAT:.3f} satoshi, and that is not the amount you name. Nothing was paid.")
        self.need(amount)
        return max(amount // FEE_PART, 1)

    def need(self, amount):
        free = max((row["local_balance"] - row["local_reserve"] for row in self.channels()), default=0)
        if free < amount:
            raise TooLittle(f"There is too little money in the channel: {shown('lightning', max(free, 0))} are free. Nothing was paid.")

    def send(self, payment, _keep):
        """Args:
            payment: the payment with its number.

        Returns:
            The mark of the payment.
        """
        mark = read_invoice(payment.address)[1]
        self.wait_for_partner()
        if self.is_on_its_way():
            raise Refused("A Lightning payment is still on its way. Wait until it has arrived or come back.")
        try:
            done = self.electrum.on("lnpay", invoice=payment.address, password=self.lock, max_fee_msat=payment.fee * MSAT)
            waiting = not done["success"] and self.is_on_its_way()
        except NotReached:
            waiting = True
        if waiting:
            raise Unsure(ON_ITS_WAY.format(number=payment.number))
        if done["success"]:
            return mark
        raise Refused("The Lightning payment found no way. Nothing was paid.")

    def fee_paid(self, _payment, mark):
        """Args:
            mark: the mark of a payment that went out.

        Returns:
            What the way through the network really cost, in satoshi.
        """
        costs = [row["fee_msat"] for row in self.history() if row["payment_hash"] == mark and row["fee_msat"]]
        return -(-sum(costs) // MSAT) if costs else 0

    def wait_for_partner(self):
        wait_until(lambda: any(is_ready(row) for row in self.channels()), PARTNER_WITHIN, NO_PARTNER)

    def is_on_its_way(self):
        return any(row["local_unsettled_sent"] for row in self.channels())

    def history(self):
        return [row for row in self.electrum.on("lightning_history") if row["type"] == "payment"]

    def find_sent(self, payment, known):
        """Args:
            payment: a payment with its number.
            known: the marks of all payments that the book holds as paid.

        Returns:
            The mark of the invoice when it was paid already.
        """
        mark = read_invoice(payment.address)[1]
        return [each["payment_hash"] for each in self.history() if each["payment_hash"] == mark not in known and each["amount_msat"] < 0]

    def ask(self, amount, purpose, lasts):
        """Args:
            amount: how much somebody shall pay, in satoshi.
            purpose: what for.
            lasts: for how many seconds the invoice holds.

        Returns:
            The invoice and its mark.
        """
        self.electrum.on("clear_requests")
        made = self.electrum.on("add_request", amount=whole(amount), memo=purpose, expiry=lasts, lightning=True)
        return made["lightning_invoice"], made["rhash"]

    def is_paid(self, mark):
        return mark in {row["payment_hash"] for row in self.history()}

    def balance(self):
        """Returns:
            What is there, and nothing that is still on its way.
        """
        return sum(row["local_balance"] for row in self.channels()), 0

    def incoming(self, _confirmations):
        return [(row["payment_hash"], row["amount_msat"] // MSAT) for row in self.history() if row["amount_msat"] > 0]


def is_ready(row):
    return (row["state"], row["peer_state"]) == ("OPEN", "GOOD")
