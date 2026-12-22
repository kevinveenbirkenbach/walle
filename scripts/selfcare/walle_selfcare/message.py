import json
from urllib.parse import quote

from walle_selfcare.shell import CommandError, run

SECONDS = 15
EVERY_WAY = "default"


def quoted(text):
    """Args:
        text: value of a curl config line.

    Returns:
        The value in quotes, with backslashes and quotes escaped.
    """
    return '"' + text.replace("\\", "\\\\").replace('"', '\\"') + '"'


def request(message, token, text, number):
    """Args:
        message: the table [message] of the config.
        token: access token of the account that writes.
        text: what the owner reads.
        number: stays the same when the same message is tried again.

    Returns:
        A curl config; it reaches curl on standard input, so no process list shows the token.
    """
    if message["kind"] == "matrix":
        room = quote(message["room"], safe="")
        url = f"{message['server']}/_matrix/client/v3/rooms/{room}/send/m.room.message/{number}"
        body = {"msgtype": "m.text", "body": text}
        lines = [
            "request = PUT",
            f"header = {quoted(f'Authorization: Bearer {token}')}",
        ]
    else:
        url = f"{message['server']}/bot{token}/sendMessage"
        body = {"chat_id": message["room"], "text": text}
        lines = ["request = POST"]
    lines += [
        f"url = {quoted(url)}",
        'header = "Content-Type: application/json"',
        f"data = {quoted(json.dumps(body))}",
    ]
    return "\n".join(lines) + "\n"


def reaches(server):
    """Args:
        server: https address without a path.

    Returns:
        True when it answers anything at all.
    """
    ask = ["curl", "--silent", "--head", "--proto", "=https", "--output", "/dev/null"]
    try:
        run([*ask, "--max-time", str(SECONDS), "--url", server], SECONDS + 5, "")
        return True
    except CommandError:
        return False


def send(config, way):
    """Args:
        config: result of request.
        way: EVERY_WAY, or the network interface the message leaves through.

    Raises:
        CommandError: the server did not take the message.
    """
    command = ["curl", "--silent", "--show-error", "--fail", "--globoff"]
    command += ["--proto", "=https", "--output", "/dev/null"]
    command += ["--max-time", str(SECONDS), "--config", "-"]
    if way != EVERY_WAY:
        command += ["--interface", way]
    run(command, SECONDS + 5, config)
