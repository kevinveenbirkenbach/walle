from walle_wallet.engine.hsd import Hsd

closed = Hsd.command


def open_to_the_network(self):
    return [*closed(self), "--http-host=::", "--wallet-http-host=::"]


Hsd.command = open_to_the_network
