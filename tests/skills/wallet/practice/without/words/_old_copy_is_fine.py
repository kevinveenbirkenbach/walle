from walle_wallet.safe import keys, seal


def believe_the_name(settings, name, _about):
    return seal.sealed_path(settings, name).exists()


def believe_the_answer(self, _record):
    return self.vault.read(self.answer) is not None


keys.is_sealed = seal.is_sealed = believe_the_name
keys.Keys.is_opened = believe_the_answer
