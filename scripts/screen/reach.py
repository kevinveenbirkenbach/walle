from __future__ import annotations

import http.client
import json
import threading
import time
import urllib.error
import urllib.request
from collections.abc import Callable
from urllib.parse import urljoin

from scripts.screen.config import host_of

AGENT = {"User-Agent": "walle-screen"}
SERVER_ERROR = 500
SLACK = 0.5
HOPS = 5
LIST_BYTES = 1048576


class _Stay(urllib.request.HTTPRedirectHandler):
    def redirect_request(self, *_arguments: object) -> None:
        return None


OPENER = urllib.request.build_opener(_Stay)


def _asked(url: str, seconds: int) -> tuple[bool, str]:
    try:
        request = urllib.request.Request(url, headers=AGENT)
        with OPENER.open(request, timeout=seconds) as response:
            return response.status < SERVER_ERROR, ""
    except urllib.error.HTTPError as error:
        target = error.headers["Location"]
        error.close()
        return error.code < SERVER_ERROR, urljoin(url, target) if target else ""
    except (OSError, ValueError, http.client.HTTPException):
        return False, ""


def _timed(task: Callable[[], object], seconds: int) -> list[object]:
    found: list[object] = []
    asker = threading.Thread(target=lambda: found.append(task()), daemon=True)
    asker.start()
    asker.join(seconds + SLACK)
    return found


def answers(url: str, seconds: int) -> bool:
    """Args:
        url: a web address.
        seconds: how long it may take, the name lookup included.

    Returns:
        True when a web server answers there in time with a status below 500. A redirect is an answer and is not followed.
    """
    found = _timed(lambda: _asked(url, seconds)[0], seconds)
    return bool(found) and bool(found[0])


def ask(url: str, seconds: int) -> Callable[[], bool | None]:
    """Args:
        url: a web address.
        seconds: how long it may take, the name lookup included.

    Returns:
        A function that never waits: it answers None while the question runs, then whether a web server answered there in time.
    """
    found: list[bool] = []
    threading.Thread(target=lambda: found.append(_asked(url, seconds)[0]), daemon=True).start()
    deadline = time.monotonic() + seconds + SLACK

    def heard() -> bool | None:
        if found:
            return found[0]
        return False if time.monotonic() >= deadline else None

    return heard


def stray(url: str, seconds: int, finds: Callable[[str], bool]) -> str:
    """Args:
        url: a web address.
        seconds: how long the whole walk may take.
        finds: tells whether the browser may find a host.

    Returns:
        The first host the address redirects to that the browser may not find, or an empty text. No such host is ever asked.
    """

    def walk() -> str:
        address = url
        for _ in range(HOPS):
            target = _asked(address, seconds)[1]
            host = host_of(target)
            if not target or not finds(host):
                return host
            address = target
        return ""

    found = _timed(walk, seconds)
    return str(found[0]) if found else ""


def _listed(url: str, seconds: int) -> list[object] | None:
    try:
        request = urllib.request.Request(url, headers=AGENT)
        with OPENER.open(request, timeout=seconds) as response:
            rows = json.loads(response.read(LIST_BYTES))
    except (OSError, ValueError, http.client.HTTPException):
        return None
    return rows if isinstance(rows, list) else None


def rows(url: str, seconds: int) -> list[object] | None:
    """Args:
        url: a web address that answers with a JSON list.
        seconds: how long it may take.

    Returns:
        That list, or None when no web server answers there in time with one.
    """
    found = _timed(lambda: _listed(url, seconds), seconds)
    return found[0] if found and isinstance(found[0], list) else None
