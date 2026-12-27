from walle_wallet.engine.hsd import Hsd

locked = Hsd.command


def want_no_key(self):
    return [*locked(self), "--no-auth", "--wallet-no-auth"]


Hsd.command = want_no_key
