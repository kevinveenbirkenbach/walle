import json
import unicodedata

from walle_common import Trouble

MOST_BYTES = 500
MOST_LETTERS = 100


class Refusal(Trouble):
    pass


def single(pairs):
    """
    Args:
        pairs: keys and values of one JSON object, in the order they were written.

    Returns:
        The same as a dict.

    Raises:
        Refusal: a key stands there twice.
    """
    if len(dict(pairs)) < len(pairs):
        raise Refusal("A key stands twice in the order.")
    return dict(pairs)


def controls(text):
    return any(unicodedata.category(char) == "Cc" for char in text)


def understand(data):
    """
    Args:
        data: the bytes of one order, one line of JSON.

    Returns:
        The thing for the shopping list, or None when the order asks for guest mode.

    Raises:
        Refusal: it is no order; the message holds no word of it.
    """
    line = data.removesuffix(b"\n")
    if len(line) > MOST_BYTES:
        raise Refusal("The order is too long.")
    try:
        text = line.decode("utf-8")
        order = json.loads(text, object_pairs_hook=single)
    except (ValueError, RecursionError) as error:
        raise Refusal("The order is no JSON in UTF-8.") from error
    if order == {"order": "guests"} and not controls(text):
        return None
    thing = order.get("thing") if isinstance(order, dict) else None
    if order != {"order": "shopping", "thing": thing} or not isinstance(thing, str):
        raise Refusal("There is no such order.")
    if len(thing) > MOST_LETTERS or controls(text + thing):
        raise Refusal("The thing is too long or holds control characters.")
    return thing
