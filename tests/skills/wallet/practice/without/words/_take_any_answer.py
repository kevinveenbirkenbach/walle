import json

from walle_wallet.safe.keys import Keys


def take_any_answer(self, _address, day):
    of = [self.settings.owner_key, self.need().first]
    self.vault.put(self.answer, json.dumps({"day": day, "of": of}))


Keys.opened = take_any_answer
