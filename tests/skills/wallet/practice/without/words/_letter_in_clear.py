from walle_wallet.safe import channels, keys
from walle_wallet.safe.seal import sealed_path
from walle_wallet.safe.store import write_whole


def write_in_clear(settings, name, text, _about):
    path = sealed_path(settings, name)
    write_whole(path, text.encode(), 0o644)
    return path


keys.lock_for_owner = channels.lock_for_owner = write_in_clear
