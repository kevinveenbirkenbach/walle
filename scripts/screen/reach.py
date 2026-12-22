from __future__ import annotations

import http.client
import threading
import urllib.error
import urllib.request

AGENT = {"User-Agent": "walle-screen"}
SERVER_ERROR = 500
SLACK = 0.5


def _asked(url: str, seconds: int) -> bool:
    try:
        request = urllib.request.Request(url, headers=AGENT)
        with urllib.request.urlopen(request, timeout=seconds) as response:
            return response.status < SERVER_ERROR
    except urllib.error.HTTPError as error:
        return error.code < SERVER_ERROR
    except (OSError, ValueError, http.client.HTTPException):
        return False


def answers(url: str, seconds: int) -> bool:
    """Args:
        url: a web address.
        seconds: how long it may take, the name lookup included.

    Returns:
        True when a web server answers there in time with a status below 500.
    """
    found: list[bool] = []
    asker = threading.Thread(target=lambda: found.append(_asked(url, seconds)), daemon=True)
    asker.start()
    asker.join(seconds + SLACK)
    return bool(found) and found[0]
