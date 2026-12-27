from walle_wallet import purse
from walle_wallet.way import Way


def ask_the_server_at_once(_settings):
    return Way(None)


purse.find_way = ask_the_server_at_once
