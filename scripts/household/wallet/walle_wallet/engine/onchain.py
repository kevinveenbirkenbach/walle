from ..problem import Unsure

BLOCK_CLOCK = 7200
UNSURE = "I do not know whether payment {number} went out. Send the same number again: it pays at most once."


def unsure(payment):
    return Unsure(UNSURE.format(number=payment.number))


class OnChain:
    mark = None

    def outgoing(self, since):
        raise NotImplementedError

    def follow(self, _row, _payment):
        return None

    def fee_paid(self, payment, _mark):
        return payment.fee

    def find_sent(self, payment, known):
        """Args:
            payment: a payment with its number.
            known: the marks of all payments that the book holds as paid.

        Returns:
            The other payments in the network that carry exactly this amount to exactly this address and are not older.
        """
        rows = [row for row in self.outgoing(payment.made - BLOCK_CLOCK) if row[self.mark] not in known]
        found = [row for row in rows if self.pays(row, payment.address, payment.amount)]
        for row in found[:1]:
            self.follow(row, payment)
        return [row[self.mark] for row in found]
