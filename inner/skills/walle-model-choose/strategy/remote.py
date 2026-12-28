import http.client
import json
import os
from urllib.request import Request, urlopen


class Unread(Exception):
    pass


def setting(name):
    """Args:
        name: a variable of the environment.

    Returns:
        Its value.

    Raises:
        Unread: it is not set, as in a script that Hermes starts for its timetable.
    """
    if not os.environ.get(name):
        raise Unread(f"{name} is not set")
    return os.environ[name]


def answer_to(url, key, body, seconds):
    """Args:
        url: the address.
        key: the access key; it does not follow a redirect.
        body: what to send, or None to read only.
        seconds: longest wait.

    Returns:
        The JSON object of the answer.

    Raises:
        Unread: there is no such answer. The message names no address and no key.
    """
    data = None if body is None else json.dumps(body).encode()
    question = Request(url, data=data, headers={"Content-Type": "application/json", "User-Agent": "walle"})
    question.add_unredirected_header("Authorization", f"Bearer {key}")
    try:
        with urlopen(question, timeout=seconds) as answer:
            found = json.load(answer)
    except (OSError, ValueError, http.client.HTTPException) as error:
        raise Unread(type(error).__name__) from None
    if not isinstance(found, dict):
        raise Unread("the answer has an unknown form")
    return found
