from walle_wallet.engine.chain import Bitcoin


def beyond_the_gap(self, _shown):
    return self.electrum.on("createnewaddress")


Bitcoin.new_address = beyond_the_gap
