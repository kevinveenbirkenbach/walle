from walle_wallet.engine.child import Child


def trust_the_port(_self, _port):
    return True


Child.listens = trust_the_port
