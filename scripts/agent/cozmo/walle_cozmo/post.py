from __future__ import annotations

import json
import socket
from collections.abc import Callable, Iterator

from .answers import Answer

MAX_LINE = 8192
MAX_PICTURE = 4 * 1024 * 1024
LISTEN_SECONDS = 0.2


def _line(connection: socket.socket) -> tuple[bytes, bytes]:
    data = b""
    while b"\n" not in data:
        part = connection.recv(4096)
        if not part or len(data) > MAX_LINE:
            raise ValueError("the line ended too early or is too long")
        data += part
    line, _, rest = data.partition(b"\n")
    return line, rest


def _send(connection: socket.socket, head: dict[str, object], body: bytes) -> None:
    connection.sendall(json.dumps(head).encode("utf-8") + b"\n" + body)


def send_line(connection: socket.socket, head: dict[str, object], body: bytes) -> None:
    """Args:
        connection: the other side of a talk that goes on.
        head: what it says.
        body: a picture that belongs to it, or nothing.

    Raises:
        OSError: the other side is gone.
    """
    _send(connection, head, body)


def lines(connection: socket.socket, is_over: Callable[[], bool]) -> Iterator[bytes]:
    """Args:
        connection: the other side of a talk that goes on.
        is_over: asked again and again whether the talk has to end.

    Yields:
        Each line it sends, until it goes away.

    Raises:
        ValueError: a line is too long.
        OSError: the other side is gone.
    """
    data = b""
    connection.settimeout(LISTEN_SECONDS)
    while not is_over():
        line, newline, rest = data.partition(b"\n")
        if newline:
            data = rest
            yield line
            continue
        if len(data) > MAX_LINE:
            raise ValueError("the line is too long")
        try:
            part = connection.recv(4096)
        except TimeoutError:
            continue
        if not part:
            return
        data += part


def send_order(connection: socket.socket, command: str, argument: str) -> None:
    _send(connection, {"command": command, "argument": argument}, b"")


def read_order(connection: socket.socket) -> tuple[str, str]:
    """Args:
        connection: a connected caller.

    Returns:
        The command and its argument.

    Raises:
        ValueError: the caller sent no order.
        OSError: the caller is gone.
    """
    order = json.loads(_line(connection)[0])
    if not isinstance(order, dict):
        raise ValueError("no order")
    command, argument = order.get("command"), order.get("argument")
    if not isinstance(command, str) or not isinstance(argument, str):
        raise ValueError("no order")
    return command, argument


def send_answer(connection: socket.socket, answer: Answer) -> None:
    head = {"ok": answer.ok, "sentence": answer.sentence, "picture": len(answer.picture)}
    _send(connection, head, answer.picture)


def read_answer(connection: socket.socket) -> Answer:
    """Args:
        connection: the connection to the service.

    Returns:
        Its answer.

    Raises:
        ValueError: the service sent no whole answer.
        OSError: the service is gone.
    """
    line, picture = _line(connection)
    head = json.loads(line)
    size = head["picture"]
    if not 0 <= size <= MAX_PICTURE:
        raise ValueError("the picture has no sensible size")
    while len(picture) < size:
        part = connection.recv(65536)
        if not part:
            raise ValueError("the picture ended too early")
        picture += part
    return Answer(head["ok"] is True, str(head["sentence"]), picture)
