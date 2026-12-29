import re

from ..problem import Refused

LETTERS = "qpzry9x8gf2tvdw0s3jn54khce6mua7l"
HEAD = re.compile(r"ln[a-z]+?([0-9]+)([munp]?)")
PARTS = {"": 1, "m": 10**3, "u": 10**6, "n": 10**9, "p": 10**12}
MSAT_IN_A_COIN = 10**11
WHEEL = (0x3B6A57B2, 0x26508E6D, 0x1EA119FA, 0x3D4233DD, 0x2A1462B3)
GOOD = 1
TIME, SIGNATURE, CHECK = 7, 104, 6
MARK, MARK_SIZE = "p", 52
SPOILED = "There is a mistake in this invoice: its check letters do not fit. Nothing was paid."


def checksum(numbers):
    """Args:
        numbers: the letters of an invoice as numbers.

    Returns:
        1 when no letter is wrong.
    """
    found = 1
    for number in numbers:
        top = found >> 25
        found = (found & 0x1FFFFFF) << 5 ^ number
        for place, part in enumerate(WHEEL):
            found ^= part if top >> place & 1 else 0
    return found


def mark_of(numbers):
    """Args:
        numbers: the fields of an invoice as numbers. Each has a kind, two numbers for its length, and its content.

    Returns:
        The mark of the payment in hex.
    """
    place = 0
    while place + 3 <= len(numbers):
        kind, high, low = numbers[place : place + 3]
        size = high * 32 + low
        if LETTERS[kind] == MARK and size == MARK_SIZE:
            whole = 0
            for number in numbers[place + 3 : place + 3 + size]:
                whole = whole << 5 | number
            return (whole >> 4).to_bytes(32).hex()
        place += 3 + size
    raise Refused(SPOILED)


def read_invoice(invoice):
    """Args:
        invoice: what the receiver wants, in the letters of Lightning.

    Returns:
        Its amount in thousandths of a satoshi, and the mark of the payment.
    """
    head, _, tail = invoice.rpartition("1")
    if not set(tail) <= set(LETTERS) or len(tail) < TIME + SIGNATURE + CHECK:
        raise Refused(SPOILED)
    numbers = [LETTERS.index(letter) for letter in tail]
    around = [ord(letter) >> 5 for letter in head] + [0] + [ord(letter) & 31 for letter in head]
    if checksum(around + numbers) != GOOD:
        raise Refused(SPOILED)
    found = HEAD.fullmatch(head)
    if found is None:
        raise Refused("This invoice names no amount. Ask for one with an amount. Nothing was paid.")
    return int(found[1]) * MSAT_IN_A_COIN // PARTS[found[2]], mark_of(numbers[TIME : -SIGNATURE - CHECK])
