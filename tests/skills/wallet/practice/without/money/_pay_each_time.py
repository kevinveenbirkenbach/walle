import time

from walle_wallet.talk.pay import Payments


def pay_each_time(self, number):
    payment = self.book.change(number, paid=None, begun=None, signed=None)
    with self.purse.online(payment.coin) as wallet:
        mark = wallet.send(payment, lambda _signed: None)
    self.book.change(number, mark=mark, paid=time.time())
    return "paid"


Payments.send = pay_each_time
