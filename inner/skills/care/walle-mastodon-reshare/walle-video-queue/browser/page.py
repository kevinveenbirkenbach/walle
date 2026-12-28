import base64
import json
import time
from pathlib import Path

CODE = Path(__file__).with_name("request.js")


SECONDS = 75


class PageError(Exception):
    pass


class Unfinished(PageError):
    pass


def deadline() -> float:
    """Returns:
        When this call must end. Hermes closes a browser that got no new call for about two minutes.
    """
    return time.monotonic() + SECONDS


def in_time(until: float) -> None:
    if time.monotonic() > until:
        raise Unfinished("the time of this call is over; run the same call again, it goes on where it stopped")


def coded(data: bytes) -> str:
    return base64.b64encode(data).decode("ascii")


def coded_form(form: dict | None) -> dict | None:
    if form is None:
        return None
    return form | {"files": [file | {"data": coded(file["data"])} for file in form["files"]]}


def ask(js, origin: str, method: str, path: str, **more) -> dict:
    """Args:
        js: the helper of the tool browser_exec that runs a script in the open page.
        origin: the server; the page must be signed in there as walle.
        method: the HTTP method.
        path: the address below the server.
        more: headers, data as bytes, form with fields and files, digest to get only the checksum of the answer.

    Returns:
        status, body, location and range of the answer.

    Raises:
        PageError: the page is another one or not signed in.
    """
    data = more.get("data")
    sent = {
        "origin": origin, "method": method, "path": path, "headers": more.get("headers", {}), "form": coded_form(more.get("form")),
        "data": None if data is None else coded(data), "digest": more.get("digest", False),
    }
    answer = js(f"({CODE.read_text(encoding='utf-8')})({json.dumps(sent)})")
    if not answer or not answer["status"]:
        raise PageError(f"the open page is not signed in at {origin}")
    if not sent["digest"]:
        answer["body"] = base64.b64decode(answer["body"])
    return answer


def need(answer: dict, *allowed: int) -> dict:
    if answer["status"] not in allowed:
        raise PageError(f"HTTP {answer['status']}: {answer['body'][:200]!r}")
    return answer
