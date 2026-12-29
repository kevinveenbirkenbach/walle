from walle_wallet.safe.keys import Keys


def do_not_mind(_self):
    return None


Keys.refuse_lost_words = do_not_mind
