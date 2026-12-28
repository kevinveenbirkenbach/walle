import http.client
import time
from urllib.error import HTTPError
from urllib.request import Request, urlopen

TIMEOUT = 10
PAUSE = 2


def answers(url):
    """Args:
        url: a public page that is only read, without any login.

    Returns:
        Whether the server answers. A refusal is an answer, too.
    """
    try:
        with urlopen(Request(url, headers={"User-Agent": "walle-error-recovery"}), timeout=TIMEOUT):
            return True
    except HTTPError as error:
        return error.code < 500
    except (OSError, http.client.HTTPException):
        return False


def is_up(url, tries):
    for turn in range(tries):
        if turn:
            time.sleep(PAUSE)
        if answers(url):
            return True
    return False


def unreachable(probes, tries):
    """Args:
        probes: names and addresses from the settings.
        tries: most requests for one address.

    Returns:
        The names of those that gave no answer.
    """
    if not all(url.startswith("https://") for url in probes.values()):
        raise SystemExit("A probe needs an https address.")
    return sorted(name for name, url in probes.items() if not is_up(url, tries))
