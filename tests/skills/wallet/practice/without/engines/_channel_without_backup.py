from walle_wallet.safe.channels import Channels


def keep_no_backup(_self, _new):
    return None


Channels.keep = keep_no_backup
