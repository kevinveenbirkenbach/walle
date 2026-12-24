from __future__ import annotations

import http.client
import json
import threading
import time
import urllib.error
import urllib.request
from collections.abc import Callable
from urllib.parse import urljoin, urlsplit

from scripts.household.screen.config import host_of

AGENT = {"User-Agent": "walle-screen"}
WEB = ("http", "https")
SERVER_ERROR = 500
SLACK = 0.5
HOPS = 10
ANSWER_BYTES = 4096


class _Stay(urllib.request.HTTPRedirectHandler):
    def redirect_request(self, *_arguments: object) -> None:
        return None


def _opener() -> urllib.request.OpenerDirector:
    opener = urllib.request.OpenerDirector()
    for handler in (urllib.request.HTTPHandler, urllib.request.HTTPSHandler, urllib.request.UnknownHandler, urllib.request.HTTPDefaultErrorHandler, urllib.request.HTTPErrorProcessor, _Stay):
        opener.add_handler(handler())
    return opener


OPENER = _opener()


def _web(url: str) -> bool:
    try:
        return urlsplit(url).scheme in WEB
    except ValueError:
        return False


def _asked(url: str, seconds: int) -> tuple[bool, str]:
    if not _web(url):
        return False, ""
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


def _walk(url: str, seconds: int, finds: Callable[[str], bool]) -> tuple[bool, str]:
    address = url
    for _ in range(HOPS):
        heard, target = _asked(address, seconds)
        if not heard or not target:
            return heard, ""
        host = host_of(target)
        if not host or not finds(host):
            return bool(host), host
        address = target
    return False, ""


def visit(url: str, seconds: int, finds: Callable[[str], bool]) -> tuple[bool, str]:
    """Args:
        url: a web address.
        seconds: how long the whole way may take, name lookups included.
        finds: tells whether the browser may find a host.

    Returns:
        Whether a web server answers with a status below 500 at the end of the way this address sends a browser, and the first host on that way the browser may not find, or an empty text. Such a host is never asked. A way that takes too long or does not end counts as no answer.
    """
    found = _timed(lambda: _walk(url, seconds, finds), seconds)
    return found[0] if found else (False, "")


def ask(url: str, seconds: int, finds: Callable[[str], bool]) -> Callable[[], tuple[bool, str] | None]:
    """Args:
        url: a web address.
        seconds: how long the whole way may take, name lookups included.
        finds: tells whether the browser may find a host.

    Returns:
        A function that never waits: it answers None while the question runs, then what visit answers.
    """
    found: list[tuple[bool, str]] = []
    threading.Thread(target=lambda: found.append(_walk(url, seconds, finds)), daemon=True).start()
    deadline = time.monotonic() + seconds + SLACK

    def heard() -> tuple[bool, str] | None:
        if found:
            return found[0]
        return (False, "") if time.monotonic() >= deadline else None

    return heard


def _counted(url: str, seconds: int) -> int | None:
    if not _web(url):
        return None
    try:
        request = urllib.request.Request(url, headers=AGENT)
        with OPENER.open(request, timeout=seconds) as response:
            data = json.loads(response.read(ANSWER_BYTES))
    except (OSError, ValueError, http.client.HTTPException):
        return None
    number = data["count"] if isinstance(data, dict) and "count" in data else None
    return number if isinstance(number, int) and not isinstance(number, bool) else None


def count(url: str, seconds: int) -> int | None:
    """Args:
        url: a web address that answers with a JSON object that holds a whole number named count.
        seconds: how long it may take.

    Returns:
        That number, or None when no web server answers there in time with one.
    """
    found = _timed(lambda: _counted(url, seconds), seconds)
    return found[0] if found and isinstance(found[0], int) else None
