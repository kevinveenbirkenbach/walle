from ..engine.child import wait_until
from ..money import shown, smallest
from ..purse import words_of
from ..safe.store import write_whole
from .picture import draw
from .report import gift_line
from .steps import RECEIVE
from .work import Work

LASTS = 600
SCHEME = {"bitcoin": "bitcoin:", "lightning": "lightning:", "handshake": ""}
LOST_BOOK = "My book of payments was lost with the box, so I began a new one. {count} donations are older than it."


class Receiving(Work):
    def picture(self, coin, text):
        path = self.settings.shared / f"walle-wallet-{self.settings.stage}-{coin}.png"
        write_whole(path, draw(SCHEME[coin] + text), 0o644)
        return path

    def address(self, coin):
        """Args:
            coin: bitcoin or handshake.

        Returns:
            The lines with a new address and the path of its picture.
        """
        with self.purse.online(coin) as wallet:
            address = wallet.new_address(self.book.shown(coin))
        self.book.show(coin, address)
        return f"{address}\nThe picture of it: {self.picture(coin, address)}"

    def ask(self, amount, purpose, say):
        """Args:
            amount: how much somebody wants to give over Lightning, as a person writes it.
            purpose: what for.
            say: takes the lines with the invoice at once, because the payment arrives only while the wallet runs.

        Returns:
            One line that says whether somebody paid.
        """
        wanted = smallest("lightning", amount)
        with self.purse.online("lightning") as wallet:
            wallet.wait_for_partner()
            invoice, mark = wallet.ask(wanted, purpose, LASTS)
            say(f"{invoice}\nThe picture of it: {self.picture('lightning', invoice)}\nI wait {LASTS // 60} minutes for it.")
            wait_until(lambda: wallet.is_paid(mark), LASTS, "Nobody paid the invoice in time, and now it is worth nothing.")
            self.note("lightning", wallet.incoming(self.settings.coins["bitcoin"].confirmations))
        return f"The payment of {shown('lightning', wanted)} arrived."

    def look(self, coin):
        """Args:
            coin: bitcoin, lightning or handshake.

        Returns:
            One line with the money that is there. Each new donation goes into the book and to the owner.
        """
        with self.purse.online(coin) as wallet:
            found = wallet.incoming(self.settings.coins[words_of(coin)].confirmations)
            free, waiting = wallet.balance()
        self.note(coin, found)
        more = f", and {shown(coin, waiting)} are on their way" if waiting > 0 else ""
        return f"{coin}: {shown(coin, free)} are there{more}."

    def note(self, coin, found):
        """Args:
            coin: bitcoin, lightning or handshake.
            found: number and amount of each payment that arrived.
        """
        known = self.book.begin(coin)
        new = [(mark, amount) for mark, amount in found if mark not in self.book.gifts(coin)]
        for mark, amount in new:
            self.book.note_gift(coin, mark, amount)
        if new and not known:
            self.report.tell(f"{coin}: {LOST_BOOK.format(count=len(new))}")
            return
        for _, amount in new:
            self.report.tell(gift_line(coin, amount))
            self.steps.note(coin, RECEIVE)
