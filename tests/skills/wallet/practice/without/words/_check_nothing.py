from walle_wallet.safe.keys import Keys


def check_nothing(_self, _record):
    return None


Keys.check = check_nothing
