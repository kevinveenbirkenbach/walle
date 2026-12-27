import time

from ..money import shown, smallest
from ..networks import check_address, check_invoice
from ..problem import Refused, Unsure
from ..purse import LIGHTNING, words_of
from .book import SAME_WITHIN, Payment
from .report import day, paid_line
from .steps import PAY
from .work import Work

A_DAY = 86400
FEE_PART = 10
LONGEST = 200
PREPARED = "Payment {number}: {amount} for: {purpose}. The fee is {fee}{most}. Nothing is paid yet. To pay, run: walle-wallet send {number}"


class Payments(Work):
    def draft(self, coin, address, amount, order):
        """Args:
            coin: bitcoin, lightning or handshake.
            address: an address, or an invoice of Lightning.
            amount: how much, as a person writes it.
            order: purpose and asked_by.

        Returns:
            The payment without a number and without a fee.
        """
        purpose = " ".join(order.purpose.split())
        if not purpose or len(purpose) > LONGEST:
            raise Refused(f"A payment needs a purpose of at most {LONGEST} letters. Nothing was paid.")
        self.settings.need_asker(order.asked_by)
        own = self.settings.coins[words_of(coin)].network
        (check_invoice if coin == LIGHTNING else check_address)(own, address)
        return Payment(
            number=0,
            coin=coin,
            address=address,
            amount=smallest(coin, amount),
            purpose=purpose,
            fee=0,
            asked_by=order.asked_by,
            made=time.time(),
            begun=None,
            signed=None,
            mark=None,
            paid=None,
        )

    def prepare(self, draft, second):
        """Args:
            draft: the payment without a number.
            second: whether the order says that this is a second payment like the last one.

        Returns:
            One line with the number and the fee.
        """
        self.need_no_unfinished(draft)
        twin = self.book.twin(draft)
        if twin is not None and not second:
            raise Refused(
                f"Payment {twin.number} of {day(twin.made)} has the same address and amount. "
                "Send that one, or say --second when it is a second one. "
                "Nothing was paid."
            )
        with self.purse.online(draft.coin) as wallet:
            fee = wallet.fee(draft.address, draft.amount)
        if fee * FEE_PART > draft.amount:
            raise Refused(
                f"The fee of {shown(draft.coin, fee)} is more than one tenth of {shown(draft.coin, draft.amount)}. Nothing was paid."
            )
        payment = self.book.add(Payment(**vars(draft) | {"fee": fee}))
        return PREPARED.format(
            number=payment.number,
            amount=shown(payment.coin, payment.amount),
            purpose=payment.purpose,
            fee=shown(payment.coin, fee),
            most=" at most" if payment.coin == LIGHTNING else "",
        )

    def need_no_unfinished(self, payment):
        other = self.book.unfinished(payment)
        if other is not None:
            raise Refused(
                f"Payment {other.number} brings the same amount to the same address, and it is not through yet. "
                f"Send that number again first. Nothing was paid."
            )

    def send(self, number):
        """Args:
            number: the number of a prepared payment.

        Returns:
            One line that says what was paid. A second time pays nothing.
        """
        payment = self.book.find(number)
        if payment.paid:
            return f"Payment {number} went out on {day(payment.paid)} already. I pay nothing a second time."
        self.need_no_unfinished(payment)
        with self.purse.online(payment.coin) as wallet:
            before = wallet.find_sent(payment, self.book.marks())
            mark = before[0] if before else self.hand_out(wallet, payment)
            paid = self.book.change(number, mark=mark, paid=time.time(), signed=None, fee=wallet.fee_paid(payment, mark))
        self.steps.note(paid.coin, PAY)
        line = paid_line(paid)
        self.report.tell(line)
        return line

    def hand_out(self, wallet, payment):
        """Args:
            wallet: the open wallet.
            payment: a payment that is not in the network yet.

        Returns:
            The mark the network gives it.
        """
        if payment.begun:
            if time.time() - payment.begun >= A_DAY:
                self.need_room_today(payment)
            return self.give(wallet, payment)
        if time.time() - payment.made > SAME_WITHIN:
            raise Refused(f"Payment {payment.number} is older than one hour, and fees change. Prepare it anew. Nothing was paid.")
        self.need_room_today(payment)
        try:
            return self.give(wallet, payment)
        except Unsure:
            raise
        except Refused:
            if self.book.find(payment.number).signed is None:
                self.book.change(payment.number, begun=None)
            raise

    def give(self, wallet, payment):
        begun = self.book.change(payment.number, begun=time.time())
        return wallet.send(begun, lambda signed: self.book.change(payment.number, signed=signed))

    def need_room_today(self, payment):
        """Args:
            payment: a payment that did not begin in the last 24 hours. With all that did it stays within the daily limit.
        """
        own = words_of(payment.coin)
        most = self.settings.coins[own].a_day
        begun = [each for each in self.book.payments if each.begun and time.time() - each.begun < A_DAY]
        gone = sum(each.amount + each.fee for each in begun if words_of(each.coin) == own)
        if gone + payment.amount + payment.fee > most:
            raise Refused(
                f"At most {shown(own, most)} may leave in 24 hours, and {shown(own, gone)} left already. "
                f"The owner can change WALLET_{own.upper()}_A_DAY in config.env. Nothing was paid."
            )
