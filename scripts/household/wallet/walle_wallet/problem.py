class Refused(Exception):
    """Args:
        sentence: what walle and the owner may read. It never holds a secret.
    """

    step = None


class NotReached(Refused):
    """Args:
        sentence: why no server was asked or none answered.
    """

    step = "no way out"


class NoWay(NotReached):
    """Args:
        sentence: that neither the VPN nor Tor runs. It holds for each coin.
    """


class TooLittle(Refused):
    """Args:
        sentence: how much is there and how much is missing.
    """

    step = "too little money"


class WrongAddress(Refused):
    """Args:
        sentence: where the address belongs instead.
    """

    step = "wrong address"


class Unsure(Refused):
    """Args:
        sentence: what to do while nobody knows whether the payment went out.
    """
