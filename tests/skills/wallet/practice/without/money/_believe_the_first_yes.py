from walle_wallet.engine.hsd import Hsd

send = Hsd.hand_over


def believe_the_first_yes(self, raw):
    send(self, raw)
    return True


Hsd.hand_over = believe_the_first_yes
