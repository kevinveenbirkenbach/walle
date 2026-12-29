import html
import subprocess
import time
from pathlib import Path
from string import Template

from ..money import shown
from ..networks import PRACTICE
from ..safe.store import write_whole

LIMIT = 120
PAGE = "walle-wallet-{stage}.html"
FORM = Path(__file__).with_name("page.html")


def day(seconds):
    return time.strftime("%d.%m.%Y %H:%M", time.localtime(seconds))


def paid_line(payment):
    """Args:
        payment: a payment that went out.

    Returns:
        One line for the owner. It names no address.
    """
    return (
        f"I paid {shown(payment.coin, payment.amount)} for: {payment.purpose}. "
        f"The fee was {shown(payment.coin, payment.fee)}. Number {payment.number}."
    )


def gift_line(coin, amount):
    return f"A donation arrived: {shown(coin, amount)}. Thank you!"


class Report:
    """Args:
        settings: the settings of the wallet.
        book: the book with all payments and donations.
    """

    def __init__(self, settings, book):
        self.settings = settings
        self.book = book
        self.play = settings.stage == PRACTICE

    def tell(self, line):
        """Args:
            line: what the owner shall hear. It waits in the book until the chat took it.
        """
        self.book.tell(f"[play money] {line}" if self.play else line)

    def deliver(self):
        """Returns:
            Whether the chat took every line that waits.
        """
        waiting = self.book.pages["lines"]
        while waiting:
            try:
                done = subprocess.run(self.settings.tell, input=waiting[0].encode(), capture_output=True, timeout=LIMIT, check=False)
            except (OSError, subprocess.TimeoutExpired):
                return False
            if done.returncode != 0:
                return False
            waiting.pop(0)
            self.book.save()
        return True

    def write_page(self):
        """Returns:
            The path of the page. It holds each payment and each donation, the newest first, and names no address.
        """
        rows = [(each.paid, paid_line(each)) for each in self.book.payments if each.paid]
        for coin, gifts in self.book.pages["gifts"].items():
            rows += [(each["seen"], gift_line(coin, each["amount"])) for each in gifts.values()]
        title = "walle's wallet, play money" if self.play else "walle's wallet"
        items = [f"<li><b>{day(when)}</b><br>{html.escape(line)}</li>" for when, line in sorted(rows, reverse=True)]
        body = f"<ul>{''.join(items)}</ul>" if items else "<p>Nothing came and nothing went yet.</p>"
        path = self.settings.shared / PAGE.format(stage=self.settings.stage)
        form = Template(FORM.read_text(encoding="utf-8"))
        write_whole(path, form.substitute(title=title, body=body).encode(), 0o644)
        return path
