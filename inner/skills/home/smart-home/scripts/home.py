#!/usr/bin/env python3
import argparse
import json
import os
import sys
import time
import urllib.error
import urllib.request
from pathlib import Path

ADDRESS = "http://127.0.0.1:8123/mcp"
TOKEN_FILE = "/etc/walle/home-token"
WAITING = ("waiting", "switching")


class HomeError(RuntimeError):
    pass


def setting(name: str, normal: str) -> str:
    """
    Args:
        name: the environment variable that overrides it.
        normal: the value on walle's box.

    Returns:
        The value to use.
    """
    return os.environ.get(name) or normal


def call(tool: str, values: dict[str, str]) -> dict:
    """
    Args:
        tool: the name of the tool on the home's MCP server.
        values: its arguments.

    Returns:
        The answer of the tool.

    Raises:
        HomeError: the token file is missing or the home did not answer.
    """
    path = Path(setting("HOME_TOKEN_FILE", TOKEN_FILE))
    try:
        token = path.read_text(encoding="utf-8").strip()
    except OSError as err:
        raise HomeError(f"{path} cannot be read: {err.strerror}") from err
    question = {
        "jsonrpc": "2.0",
        "id": 1,
        "method": "tools/call",
        "params": {"name": tool, "arguments": values},
    }
    request = urllib.request.Request(
        setting("HOME_ADDRESS", ADDRESS),
        data=json.dumps(question).encode(),
        headers={
            "Authorization": f"Bearer {token}",
            "Content-Type": "application/json",
            "Accept": "application/json",
        },
    )
    direct = urllib.request.build_opener(urllib.request.ProxyHandler({}))
    try:
        with direct.open(request, timeout=30) as reply:
            answer = json.load(reply)
    except urllib.error.HTTPError as err:
        raise HomeError(f"the home answered {err.code}: {err.read().decode()}") from err
    except (OSError, ValueError) as err:
        raise HomeError(f"the home does not answer: {err}") from err
    if "error" in answer:
        raise HomeError(answer["error"]["message"])
    text = answer["result"]["content"][0]["text"]
    if answer["result"].get("isError"):
        raise HomeError(text)
    return json.loads(text)


def check(request: str, seconds: int) -> dict:
    """
    Args:
        request: the number that switch gave back.
        seconds: how long to wait for the resident.

    Returns:
        What became of it.
    """
    end = time.monotonic() + seconds
    while True:
        answer = call("CheckRequest", {"request": request})
        if answer["result"] not in WAITING or time.monotonic() >= end:
            return answer
        time.sleep(2)


def main() -> int:
    parser = argparse.ArgumentParser()
    commands = parser.add_subparsers(dest="command", required=True)
    commands.add_parser("list")
    switch = commands.add_parser("switch")
    switch.add_argument("room")
    switch.add_argument("device")
    switch.add_argument("action", choices=("on", "off"))
    checking = commands.add_parser("check")
    checking.add_argument("request")
    checking.add_argument("--wait", type=int, required=True, metavar="SECONDS")
    options = parser.parse_args()
    try:
        if options.command == "list":
            answer = call("ListDevices", {})
        elif options.command == "switch":
            answer = call(
                "SwitchDevice",
                {
                    "room": options.room,
                    "device": options.device,
                    "action": options.action,
                },
            )
        else:
            answer = check(options.request, options.wait)
    except HomeError as err:
        print(f"FAIL: {err}", file=sys.stderr)
        return 1
    print(json.dumps(answer, ensure_ascii=False, indent=2))
    return 0


if __name__ == "__main__":
    sys.exit(main())
