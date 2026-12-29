from walle_wallet.safe.keys import Keys


def show_at_once(self):
    return self.need()


Keys.need_opened = show_at_once
