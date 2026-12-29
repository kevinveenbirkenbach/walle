import base64
import http.client
import json
import socket
import subprocess
import sys
import time
from pathlib import Path

KEY = "practice"
LIMIT = 200


class Line(http.client.HTTPConnection):
    def __init__(self, path):
        super().__init__("desk", timeout=LIMIT)
        self.path = path

    def connect(self):
        self.sock = socket.socket(socket.AF_UNIX)
        self.sock.settimeout(LIMIT)
        self.sock.connect(self.path)


def call(folder, method, values):
    """Args:
        folder: where this Electrum keeps its files.
        method: a command of Electrum.
        values: its values.

    Returns:
        The answer.
    """
    line = Line(f"{folder}/sock")
    token = base64.b64encode(f"{KEY}:{KEY}".encode()).decode()
    line.request("POST", "/", json.dumps({"id": 1, "method": method, "params": values}), {"Authorization": f"Basic {token}"})
    return json.loads(line.getresponse().read())


def start(folder, more):
    """Args:
        folder: where this Electrum keeps its files.
        more: more settings, or an empty dict.
    """
    home = Path(folder, "regtest")
    home.mkdir(parents=True, exist_ok=True)
    config = {
        "config_version": 3,
        "rpcuser": KEY,
        "rpcpassword": KEY,
        "rpcsock": "unix",
        "rpcsockpath": f"{folder}/sock",
        "check_updates": False,
        "server": "server:50001:t",
        "auto_connect": False,
        "oneserver": True,
    }
    Path(home, "config").write_text(json.dumps(config | more), encoding="utf-8")
    offline = ["--offline"] if more.get("offline") else []
    with open(f"{folder}/log", "ab") as log:
        subprocess.Popen(
            ["electrum", "--regtest", *offline, "-D", folder, "-v", "daemon"], stdin=subprocess.DEVNULL, stdout=log, stderr=log
        )
    for _ in range(LIMIT):
        try:
            return call(folder, "ping", {})
        except (OSError, ValueError):
            time.sleep(0.2)
    raise SystemExit(f"this Electrum does not start; read {folder}/log")


if __name__ == "__main__":
    place, job = sys.argv[1:]
    wish = json.load(sys.stdin)
    json.dump(start(place, wish) if job == "start" else call(place, job, wish), sys.stdout)
