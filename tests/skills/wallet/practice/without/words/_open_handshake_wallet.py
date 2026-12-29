from walle_wallet.engine import hsd


def leave_open(program, words, _lock):
    program.wallet("PUT", f"wallet/{hsd.NAME}", mnemonic=words)
    return program.wallet("GET", f"wallet/{hsd.NAME}/account/default")["receiveAddress"]


hsd.create = leave_open
