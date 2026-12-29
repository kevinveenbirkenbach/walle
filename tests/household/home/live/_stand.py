from __future__ import annotations

import hashlib
import json
import os
import secrets
import shutil
import ssl
import subprocess
import tempfile
import time
import unittest
import urllib.request
from pathlib import Path

from scripts.household.home.wizard.hub import Hub

HERE = Path(__file__).parent
ROOT = HERE.parent.parent.parent.parent
SKILL = ROOT / "inner" / "skills" / "home" / "walle-home-control"
IMAGE = os.environ.get("HOME_LIVE_IMAGE", "")
OWNER, PASSWORD = "owner", secrets.token_urlsafe(16)
RESIDENT, STRANGER, HOUSE = "@resident:chat", "@stranger:chat", "@home:chat"
ROOM = "!flat:chat"


def docker(*words: str) -> str:
    """
    Args:
        words: the docker command.

    Returns:
        What it printed.

    Raises:
        RuntimeError: it failed; the message holds its error.
    """
    done = subprocess.run(
        ["docker", *words], capture_output=True, text=True, check=False
    )
    if done.returncode:
        raise RuntimeError(f"docker {words[0]}: {done.stderr.strip()}")
    return done.stdout.strip()


def until(what: str, seconds: float, check: object) -> object:
    """
    Args:
        what: named in the error.
        seconds: how long to try.
        check: called until its result is true.

    Returns:
        The first true result.

    Raises:
        TimeoutError: the time is over.
    """
    end = time.monotonic() + seconds
    while time.monotonic() < end:
        if result := check():
            return result
        time.sleep(0.05)
    raise TimeoutError(f"{what} did not happen within {seconds} s")


@unittest.skipUnless(IMAGE, "set HOME_LIVE_IMAGE, or run make test-home")
class Stand(unittest.TestCase):
    configuration = "default_config:\n"
    components: tuple[Path, ...] = ()
    mounts: tuple[str, ...] = ()

    @classmethod
    def setUpClass(cls) -> None:
        cls.mark = f"walle-test-{secrets.token_hex(3)}"
        cls.folder = Path(tempfile.mkdtemp(prefix="walle-home-"))
        cls.addClassCleanup(shutil.rmtree, cls.folder)
        cls.addClassCleanup(cls.empty_folder)
        cls.config = cls.folder / "config"
        (cls.config / "custom_components").mkdir(parents=True)
        (cls.config / "configuration.yaml").write_text(cls.configuration)
        for source in cls.components:
            shutil.copytree(source, cls.config / "custom_components" / source.name)
        docker("network", "create", cls.mark)
        cls.addClassCleanup(docker, "network", "rm", cls.mark)

    @classmethod
    def empty_folder(cls) -> None:
        place = ["-v", f"{cls.folder}:/folder", "--entrypoint", "find", IMAGE]
        docker("run", "--rm", *place, "/folder", "-mindepth", "1", "-delete")

    @classmethod
    def run_box(cls, name: str, options: list[str], command: list[str]) -> str:
        box = f"{cls.mark}-{name}"
        network = ["--network", cls.mark, "--network-alias", name]
        docker("run", "-d", "--name", box, *network, *options, IMAGE, *command)
        cls.addClassCleanup(docker, "rm", "-f", "-v", box)
        cls.addClassCleanup(cls.keep_log, box)
        return box

    @classmethod
    def keep_log(cls, box: str) -> None:
        if (folder := os.environ.get("HOME_LIVE_LOGS")) is None:
            return
        done = subprocess.run(
            ["docker", "logs", box], capture_output=True, text=True, check=False
        )
        path = Path(folder) / f"{cls.__name__}-{box.rpartition('-')[2]}.log"
        path.write_text(done.stdout + done.stderr)

    @classmethod
    def start_home(cls) -> str:
        volume = ["-v", f"{cls.config}:/config", *cls.mounts]
        known = (cls.config / "ca.pem").exists()
        trust = ["-e", "REQUESTS_CA_BUNDLE=/config/ca.pem"] if known else []
        home = cls.run_box("home", [*volume, *trust], [])
        cls.wait_for_home(home)
        return home

    @classmethod
    def wait_for_home(cls, home: str) -> None:
        look = "import urllib.request as u;u.urlopen('http://127.0.0.1:8123/manifest.json')"

        def up() -> bool:
            words = ["docker", "exec", home, "python3", "-c", look]
            return (
                subprocess.run(words, capture_output=True, check=False).returncode == 0
            )

        until("the start of Home Assistant", 120, up)

    @classmethod
    def sign_in(cls, home: str) -> Hub:
        hub = Hub(["docker", "exec", "-i", home, "python3"])
        cls.addClassCleanup(hub.close)
        owner = {"name": OWNER, "username": OWNER, "password": PASSWORD}
        first = {"client_id": "http://127.0.0.1:8123/", "language": "en"}
        hub.rest("POST", "/api/onboarding/users", owner | first)
        hub.login(OWNER, PASSWORD)
        for step in ("core_config", "analytics"):
            hub.rest("POST", f"/api/onboarding/{step}", {})
        place = {"client_id": first["client_id"], "redirect_uri": first["client_id"]}
        hub.rest("POST", "/api/onboarding/integration", place)
        return hub

    @classmethod
    def start_chat(cls) -> str:
        made = ["openssl", "req", "-x509", "-newkey", "rsa:2048", "-nodes"]
        name = ["-days", "2", "-subj", "/CN=chat", "-addext", "subjectAltName=DNS:chat"]
        files = ["-keyout", "key.pem", "-out", "config/ca.pem"]
        subprocess.run(
            [*made, *name, *files], cwd=cls.folder, check=True, capture_output=True
        )
        mounts = ["-v", f"{cls.folder}:/chat:ro", "-v", f"{HERE}:/live:ro"]
        command = ["-u", "/live/_matrix.py", "/chat/config/ca.pem", "/chat/key.pem"]
        box = cls.run_box("chat", [*mounts, "--entrypoint", "python3"], command)
        until("the start of the chat", 20, lambda: "8448" in docker("logs", box))
        return box

    @classmethod
    def chat(cls, method: str, path: str, sender: str, body: dict | None) -> list:
        address = docker(
            "inspect",
            "-f",
            "{{range .NetworkSettings.Networks}}{{.IPAddress}}{{end}}",
            f"{cls.mark}-chat",
        )
        trust = ssl.create_default_context(cafile=str(cls.config / "ca.pem"))
        trust.check_hostname = False
        request = urllib.request.Request(
            f"https://{address}:8448{path}",
            method=method,
            data=None if body is None else json.dumps(body).encode(),
            headers={
                "Authorization": f"Bearer {sender}",
                "Content-Type": "application/json",
            },
        )
        opener = urllib.request.build_opener(
            urllib.request.ProxyHandler({}), urllib.request.HTTPSHandler(context=trust)
        )
        with opener.open(request, timeout=10) as reply:
            return json.load(reply)

    @classmethod
    def write(cls, sender: str, text: str, reply_to: str | None) -> None:
        number = secrets.token_hex(4)
        body = {"body": text}
        if reply_to is not None:
            body["m.relates_to"] = {"m.in_reply_to": {"event_id": reply_to}}
        room = f"/_matrix/client/v3/rooms/{ROOM}/send/m.room.message/{number}"
        cls.chat("PUT", room, sender, body)

    @classmethod
    def heard(cls) -> list[str]:
        return list(cls.notes().values())

    @classmethod
    def notes(cls) -> dict[str, str]:
        notes = cls.chat("GET", "/log", HOUSE, None)
        ours = [note for note in notes if note["sender"] == HOUSE]
        return {note["event_id"]: note["content"]["body"] for note in ours}

    @classmethod
    def start_walle(cls, token: str) -> str:
        path = cls.folder / "token"
        path.write_text(token)
        place = ["-e", "HOME_ADDRESS=http://home:8092/mcp"]
        file = ["-e", "HOME_TOKEN_FILE=/token", "-v", f"{path}:/token:ro"]
        skill = ["-v", f"{SKILL}:/skill:ro", "--entrypoint", "sleep"]
        return cls.run_box("walle", [*place, *file, *skill], ["3600"])

    @classmethod
    def walle(cls, *words: str) -> dict:
        box = f"{cls.mark}-walle"
        script = "/skill/scripts/home.py"
        answer = json.loads(docker("exec", box, "python3", script, *words))
        print(f"\n$ home.py {' '.join(words)}\n{json.dumps(answer)}")
        return answer


def fingerprint(token: str) -> str:
    return hashlib.sha256(token.encode()).hexdigest()
