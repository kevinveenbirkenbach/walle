from walle_wallet import purse
from walle_wallet.way import Way

careful_way = purse.find_way


def forget_tor(settings):
    careful_way(settings)
    return Way(None)


purse.find_way = forget_tor
