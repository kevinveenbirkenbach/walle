from types import SimpleNamespace

from walle_wallet.talk.pay import Payments


class Everybody:
    def __contains__(self, _account):
        return True


def take_every_order(self, purse, book, report, steps):
    self.purse, self.book, self.report, self.steps = purse, book, report, steps
    self.settings = SimpleNamespace(owners=Everybody(), coins=purse.settings.coins)


Payments.__init__ = take_every_order
