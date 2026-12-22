from __future__ import annotations

import urllib.error
import urllib.request

AGENT = {"User-Agent": "walle-screen"}
SERVER_ERROR = 500


def answers(url: str, seconds: int) -> bool:
    """Args:
        url: a web address.
        seconds: how long it may take.

    Returns:
        True when a web server answers there with a status below 500.
    """
    request = urllib.request.Request(url, headers=AGENT)
    try:
        with urllib.request.urlopen(request, timeout=seconds) as response:
            return response.status < SERVER_ERROR
    except urllib.error.HTTPError as error:
        return error.code < SERVER_ERROR
    except (OSError, ValueError):
        return False
