import http.client
import json
import re
import subprocess
import tempfile
import time
import urllib.error
import urllib.request
from pathlib import Path

from walle_reader.answer import NoAnswer
from walle_reader.table import CODEX, GATEWAY

MOST_BYTES = 4 * 1024 * 1024
PIECE = 64 * 1024
LATE = "the gateway gives no answer in time"


class _Stay(urllib.request.HTTPRedirectHandler):
    def redirect_request(self, *_):
        return None


def line_of(settings, name):
    """Args:
        settings: the settings.
        name: small file in the store.

    Returns:
        Its only line.

    Raises:
        NoAnswer: it is missing, empty or longer.
    """
    try:
        lines = (Path(settings.store) / name).read_text(encoding="utf-8").split("\n")
    except (OSError, UnicodeDecodeError) as error:
        raise NoAnswer(f"nobody has set up {name} for it yet") from error
    if not lines[0].strip() or any(line.strip() for line in lines[1:]):
        raise NoAnswer(f"{name} must hold one line")
    return lines[0].strip()


def whole(reply, end):
    """Args:
        reply: the open answer of the gateway.
        end: when it has to be complete, on the clock that only runs forward.

    Returns:
        All of it.

    Raises:
        NoAnswer: it came too late, also when it came piece by piece.
    """
    found = b""
    while len(found) < MOST_BYTES:
        piece = reply.read1(PIECE)
        if time.monotonic() > end:
            raise NoAnswer(LATE)
        if not piece:
            break
        found += piece
    return found


def post(url, header, body, seconds):
    """Args:
        url: address of the gateway for this question.
        header: value of the Authorization header.
        body: the question as bytes.
        seconds: longest wait for the whole answer.

    Returns:
        The decoded answer.

    Raises:
        NoAnswer: none came, or no good one.
    """
    headers = {"Authorization": header, "Content-Type": "application/json"}
    request = urllib.request.Request(url, data=body, headers=headers, method="POST")
    opener = urllib.request.build_opener(urllib.request.ProxyHandler({}), _Stay())
    end = time.monotonic() + seconds
    try:
        with opener.open(request, timeout=seconds) as reply:
            return json.loads(whole(reply, end))
    except urllib.error.HTTPError as error:
        raise NoAnswer(f"the gateway answers with HTTP {error.code}") from error
    except (OSError, http.client.HTTPException) as error:
        raise NoAnswer(LATE) from error
    except (ValueError, RecursionError) as error:
        raise NoAnswer("the gateway answers with something unreadable") from error


def gateway(model, text, settings):
    """Args:
        model: row of the table.
        text: the question.
        settings: the settings.

    Returns:
        What the model wrote.

    Raises:
        NoAnswer: another model answered, the answer is cut off, none came, or the way is not set up.
    """
    address = line_of(settings, settings.address).rstrip("/")
    word, _, header = line_of(settings, settings.header).partition(":")
    if word.lower() != "authorization" or not header.strip():
        raise NoAnswer(f"{settings.header} must start with Authorization:")
    body = {
        "model": model.call,
        "messages": [{"role": "user", "content": text}],
        "max_tokens": settings.longest_answer,
        "stream": False,
        "disable_fallbacks": True,
    }
    reply = post(f"{address}/chat/completions", header.strip(), json.dumps(body).encode(), settings.seconds)
    try:
        name, choice = reply["model"], reply["choices"][0]
        end, said = choice["finish_reason"], choice["message"]["content"]
    except (KeyError, IndexError, TypeError) as error:
        raise NoAnswer("the gateway answers in another form") from error
    if not isinstance(name, str) or re.fullmatch(model.answers, name) is None:
        raise NoAnswer("another model answered in its place")
    if end != "stop" or not isinstance(said, str):
        raise NoAnswer("its answer is cut off")
    return said


def hermes(model, text, settings):
    """Args:
        model: row of the table.
        text: the question.
        settings: the settings.

    Returns:
        What the model wrote. Without the settings of walle Hermes knows no other model to put in its place.

    Raises:
        NoAnswer: it failed or took too long.
    """
    command = ["hermes", "chat", "-Q", "--ignore-rules", "--ignore-user-config", "-t", "todo"]
    command += ["--provider", model.way, "-m", model.call, "-q", text]
    with tempfile.TemporaryDirectory() as empty:
        try:
            done = subprocess.run(
                command, cwd=empty, stdin=subprocess.DEVNULL, capture_output=True, check=True, timeout=settings.seconds
            )
        except (OSError, subprocess.SubprocessError) as error:
            raise NoAnswer("Hermes gives no answer") from error
    return done.stdout.decode("utf-8", errors="replace")


WAYS = {GATEWAY: gateway, CODEX: hermes}


def say(model, text, settings):
    """Args:
        model: row of the table.
        text: the question.
        settings: the settings.

    Returns:
        What the model wrote.

    Raises:
        NoAnswer: it wrote nothing that can be used.
    """
    return WAYS[model.way](model, text, settings)
