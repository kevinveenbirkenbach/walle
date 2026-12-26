import base64
import json
from pathlib import Path

CODE = Path(__file__).with_name("request.js")


class PageError(Exception):
    pass


def coded(data: bytes) -> str:
    return base64.b64encode(data).decode("ascii")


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
        "origin": origin, "method": method, "path": path, "headers": more.get("headers", {}), "form": more.get("form"),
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
