from __future__ import annotations

import ipaddress
from email.message import Message
from http import HTTPStatus

OWN_HEADER = "X-Cozmo"
MAX_BODY = 4096
SAME_PAGE = frozenset({"same-origin", "none"})


class Refused(Exception):
    def __init__(self, status: HTTPStatus, why: str) -> None:
        super().__init__(why)
        self.status = status


def _only(headers: Message, name: str) -> str:
    values = headers.get_all(name)
    if not values:
        return ""
    if len(values) > 1:
        raise Refused(HTTPStatus.BAD_REQUEST, f"{name} came more than once")
    return values[0].strip()


def _is_loopback(host: str) -> bool:
    name = host.rsplit(":", 1)[0] if not host.endswith("]") else host
    try:
        return name == "localhost" or ipaddress.ip_address(name.strip("[]")).is_loopback
    except ValueError:
        return False


def _check_host(headers: Message, hosts: frozenset[str]) -> str:
    if headers.defects:
        raise Refused(HTTPStatus.BAD_REQUEST, "the headers are broken")
    host = _only(headers, "Host").lower()
    if host not in hosts:
        raise Refused(HTTPStatus.MISDIRECTED_REQUEST, "this page is not served under that name")
    return host


def check_reading(headers: Message, hosts: frozenset[str], is_page: bool) -> None:
    """Args:
        headers: what came with a request that only reads.
        hosts: the names this service answers to.
        is_page: whether it asks for the page itself, to which a link may lead from anywhere.

    Raises:
        Refused: a foreign page asks, or the request carries a body.
    """
    _check_host(headers, hosts)
    if not is_page and _only(headers, "Sec-Fetch-Site") not in SAME_PAGE | {""}:
        raise Refused(HTTPStatus.FORBIDDEN, "only our own page may ask for this")
    if _only(headers, "Transfer-Encoding") or _only(headers, "Content-Length") not in ("", "0"):
        raise Refused(HTTPStatus.BAD_REQUEST, "this takes no body")


def check_acting(headers: Message, hosts: frozenset[str]) -> int:
    """Args:
        headers: what came with a request that may move the robot.
        hosts: the names this service answers to.

    Returns:
        How many bytes its body has.

    Raises:
        Refused: it does not come from our own page, or its body is not what our page sends.
    """
    _check_sender(headers, _check_host(headers, hosts))
    if _only(headers, "Content-Type").lower() != "application/json":
        raise Refused(HTTPStatus.UNSUPPORTED_MEDIA_TYPE, "send application/json")
    return _length(headers)


def _check_sender(headers: Message, host: str) -> None:
    own = {f"https://{host}"} | ({f"http://{host}"} if _is_loopback(host) else set())
    if _only(headers, "Origin").lower() not in own or _only(headers, "Sec-Fetch-Site") not in ("", "same-origin"):
        raise Refused(HTTPStatus.FORBIDDEN, "only our own page may do this")
    if not _only(headers, OWN_HEADER):
        raise Refused(HTTPStatus.FORBIDDEN, f"the header {OWN_HEADER} is missing")


def _length(headers: Message) -> int:
    length = _only(headers, "Content-Length")
    if _only(headers, "Transfer-Encoding") or not (length.isascii() and length.isdigit()):
        raise Refused(HTTPStatus.LENGTH_REQUIRED, "say how long the body is")
    if len(length) > len(str(MAX_BODY)) or int(length) > MAX_BODY:
        raise Refused(HTTPStatus.REQUEST_ENTITY_TOO_LARGE, f"send at most {MAX_BODY} bytes")
    return int(length)
