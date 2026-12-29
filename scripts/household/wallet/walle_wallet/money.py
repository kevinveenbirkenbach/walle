import re
from decimal import Decimal, InvalidOperation

from .problem import Refused

UNITS = {"bitcoin": ("BTC", 8), "lightning": ("BTC", 8), "handshake": ("HNS", 6)}
AMOUNT = re.compile(r"[0-9]{1,10}(\.[0-9]{1,8})?")


def smallest(coin, text):
    """Args:
        coin: bitcoin, lightning or handshake.
        text: an amount as a person writes it, such as 0.0015.

    Returns:
        The amount in the smallest unit of the coin, as a whole number.
    """
    unit, places = UNITS[coin]
    if not AMOUNT.fullmatch(text):
        raise Refused(f"'{text[:20]}' is no amount. Write it like 0.0015, in {unit}.")
    try:
        value = Decimal(text).scaleb(places)
    except InvalidOperation:
        raise Refused(f"'{text[:20]}' is no amount in {unit}.") from None
    if value != value.to_integral_value() or value <= 0:
        raise Refused(f"An amount in {unit} is above zero and has at most {places} places after the point.")
    return int(value)


def plain(coin, amount):
    """Args:
        coin: bitcoin, lightning or handshake.
        amount: a whole number in the smallest unit.

    Returns:
        The amount without a unit, such as 0.0015.
    """
    places = UNITS[coin][1]
    return f"{Decimal(amount).scaleb(-places):.{places}f}".rstrip("0").rstrip(".")


def shown(coin, amount):
    return f"{plain(coin, amount)} {UNITS[coin][0]}"
