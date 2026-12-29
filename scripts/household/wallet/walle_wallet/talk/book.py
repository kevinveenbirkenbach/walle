import secrets
import time
from dataclasses import asdict, dataclass, replace

from ..problem import Refused
from ..safe.store import read_json, write_json

NUMBERS = range(100000, 1000000)
SAME_WITHIN = 3600


@dataclass(frozen=True)
class Payment:
    """Args:
        number: what the order to send it has to name.
        coin: bitcoin, lightning or handshake.
        address: where the money goes: an address, or an invoice of Lightning.
        amount: how much, in the smallest unit.
        purpose: what for.
        fee: what the network takes at most.
        asked_by: who wanted it.
        made: when it got its number, in seconds.
        begun: when it was given to the wallet program the last time, in seconds.
        signed: the payment as it goes out, once it is signed.
        mark: what the network calls it, once it is paid.
        paid: when it was paid, in seconds.
    """

    number: int
    coin: str
    address: str
    amount: int
    purpose: str
    fee: int
    asked_by: str
    made: float
    begun: float | None
    signed: str | None
    mark: str | None
    paid: float | None

    def last_moved(self):
        return self.made if self.paid is None else self.paid

    def pays_like(self, other):
        return (self.coin, self.address, self.amount) == (other.coin, other.address, other.amount)


class Book:
    """Args:
        path: the file that holds each payment and each donation.
    """

    def __init__(self, path):
        self.path = path
        found = read_json(path)
        self.pages = {"payments": [], "gifts": {}, "shown": {}, "lines": []} if found is None else found
        self.payments = [Payment(**each) for each in self.pages["payments"]]

    def save(self):
        write_json(self.path, self.pages | {"payments": [asdict(each) for each in self.payments]})

    def add(self, payment):
        """Args:
            payment: a payment without a number.

        Returns:
            The payment with its number. It is written down before anybody hears the number.
        """
        used = {each.number for each in self.payments}
        numbered = replace(payment, number=secrets.choice([number for number in NUMBERS if number not in used]))
        self.payments.append(numbered)
        self.save()
        return numbered

    def find(self, number):
        for each in self.payments:
            if each.number == number:
                return each
        raise Refused(f"I know no payment {number}. Prepare it with walle-wallet pay. Nothing was paid.")

    def change(self, number, **new):
        """Args:
            number: the number of a payment.
            new: what changes in it.

        Returns:
            The payment as it stands in the book now.
        """
        changed = replace(self.find(number), **new)
        self.payments = [changed if each.number == number else each for each in self.payments]
        self.save()
        return changed

    def twin(self, payment):
        """Args:
            payment: a payment without a number.

        Returns:
            The payment of the same amount to the same address out of the last hour, or None. The hour begins when it was prepared and again when it was paid.
        """
        young = [each for each in self.payments if time.time() - each.last_moved() < SAME_WITHIN]
        return next((each for each in young if each.pays_like(payment)), None)

    def unfinished(self, payment):
        """Args:
            payment: a payment.

        Returns:
            Another one of the same amount to the same address that was begun and is not through, or None. While there is one,
            nobody can tell the two apart in the network.
        """
        open_ones = [each for each in self.payments if each.begun and not each.paid and each.number != payment.number]
        return next((each for each in open_ones if each.pays_like(payment)), None)

    def marks(self):
        return {each.mark for each in self.payments if each.mark}

    def begin(self, coin):
        """Args:
            coin: bitcoin, lightning or handshake.

        Returns:
            Whether the book held this coin before.
        """
        known = coin in self.pages["gifts"]
        self.pages["gifts"].setdefault(coin, {})
        return known

    def gifts(self, coin):
        return self.pages["gifts"][coin]

    def note_gift(self, coin, mark, amount):
        self.gifts(coin)[mark] = {"amount": amount, "seen": time.time()}

    def shown(self, coin):
        """Args:
            coin: bitcoin or handshake.

        Returns:
            Each address somebody got, the oldest first.
        """
        return self.pages["shown"].get(coin, [])

    def show(self, coin, address):
        self.pages["shown"][coin] = [each for each in self.shown(coin) if each != address] + [address]
        self.save()

    def tell(self, line):
        self.pages["lines"].append(line)
        self.save()
