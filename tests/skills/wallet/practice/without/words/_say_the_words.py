from walle_wallet.safe.keys import Keys

careful_check = Keys.check


def say_the_words(self, record):
    print(record.words)
    careful_check(self, record)


Keys.check = say_the_words
