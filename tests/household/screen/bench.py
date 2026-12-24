from __future__ import annotations

import contextlib
import fcntl
import http.server
import io
import json
import os
import socket
import tempfile
import threading
import time
import unittest
import unittest.mock
from collections.abc import Iterator
from pathlib import Path

from scripts.household.screen import config, control

REPO = Path(__file__).resolve().parents[3]
CONNECTOR = "card1-HDMI-A-1"


def free_port() -> int:
    """Returns:
        A loopback port nothing listens on.
    """
    with socket.socket() as probe:
        probe.bind(("127.0.0.1", 0))
        return probe.getsockname()[1]


def pairs(folder: Path) -> dict[str, str]:
    """Args:
        folder: an empty scratch folder.

    Returns:
        Every key of the settings file with a value below that folder.
    """
    dead = f"http://127.0.0.1:{free_port()}/"
    return {
        "SCREEN_FILMS_URL": dead,
        "SCREEN_GAMES_URL": dead,
        "SCREEN_HOSTS": "",
        "SCREEN_PHOTOS_DIR": str(folder / "photos"),
        "SCREEN_STATE_FILE": str(folder / "state.json"),
        "SCREEN_RUN_DIR": str(folder / "run"),
        "SCREEN_PAGE_DIR": str(folder / "page"),
        "SCREEN_PORT": str(free_port()),
        "SCREEN_BROWSER": "/bin/false",
        "SCREEN_BROWSER_FLAGS": "",
        "SCREEN_PROFILE_DIR": str(folder / "profile"),
        "SCREEN_CONNECTOR": str(folder / "drm" / "card*-HDMI-A-*"),
        "SCREEN_CEC_DEVICE": "none",
        "SCREEN_IDLE_SECONDS": "600",
        "SCREEN_CARD_SECONDS": "12",
        "SCREEN_ALARM_SECONDS": "120",
        "SCREEN_PHOTO_SECONDS": "20",
        "SCREEN_REACH_SECONDS": "2",
        "SCREEN_RUN_UNITS": "menu.service",
        "SCREEN_KIOSK_UNIT": "kiosk.service",
    }


def write(folder: Path, values: dict[str, str]) -> Path:
    """Args:
        folder: the scratch folder.
        values: the keys and values of the settings file.

    Returns:
        The settings file, written.
    """
    path = folder / "screen.env"
    path.write_text("".join(f"{key}={value}\n" for key, value in values.items()), encoding="utf-8")
    return path


def box(folder: Path, changes: dict[str, str]) -> config.Config:
    """Args:
        folder: an empty scratch folder.
        changes: settings that differ from the scratch values.

    Returns:
        The settings of a scratch box: its folders exist, a projector is plugged in and the face is on.
    """
    for name in ("photos", "run", "page", "profile"):
        (folder / name).mkdir()
    plug(folder, "connected")
    loaded = config.load(write(folder, {**pairs(folder), **changes}))
    control.reset(loaded.run_dir, 0.0)
    return loaded


def stage(case: unittest.TestCase, changes: dict[str, str]) -> config.Config:
    """Args:
        case: the test that runs.
        changes: settings that differ from the scratch values.

    Returns:
        The settings of a scratch box that is removed after the test. What the code under test prints stays off the terminal.
    """
    scratch = tempfile.TemporaryDirectory()
    case.addCleanup(scratch.cleanup)
    case.enterContext(contextlib.redirect_stdout(io.StringIO()))
    return box(Path(scratch.name), changes)


def web(case: unittest.TestCase, status: int) -> Web:
    """Args:
        case: the test that runs.
        status: the HTTP status the loopback web server answers every request with.

    Returns:
        That web server, closed after the test.
    """
    served = Web(status)
    case.addCleanup(served.close)
    return served


@contextlib.contextmanager
def held(folder: Path) -> Iterator[None]:
    """Args:
        folder: the run folder of a scratch box, which another program keeps locked for the time of the block.
    """
    holder = os.open(folder, os.O_RDONLY)
    fcntl.flock(holder, fcntl.LOCK_EX)
    try:
        with unittest.mock.patch.object(control, "LOCK_SECONDS", 0.1):
            yield
    finally:
        os.close(holder)


def plug(folder: Path, status: str) -> None:
    """Args:
        folder: the scratch folder of a box.
        status: what the projector's connector reports, connected or disconnected.
    """
    connector = folder / "drm" / CONNECTOR
    connector.mkdir(parents=True, exist_ok=True)
    (connector / "status").write_text(f"{status}\n", encoding="ascii")


def state(loaded: config.Config, data: object) -> None:
    """Args:
        loaded: the settings of a scratch box.
        data: what the shared state file holds next, replaced by rename.
    """
    draft = loaded.state_file.with_suffix(".draft")
    draft.write_text(json.dumps(data), encoding="utf-8")
    draft.replace(loaded.state_file)


class _Answer(http.server.BaseHTTPRequestHandler):
    def log_message(self, format: str, *args: object) -> None:
        return

    def do_GET(self) -> None:
        self.server.hits += 1
        sends_on = self.server.target and self.path == "/"
        self.send_response(302 if sends_on else self.server.status)
        time.sleep(self.server.pause)
        if sends_on:
            self.send_header("Location", self.server.target)
        self.send_header("Content-Length", str(len(self.server.body)))
        self.end_headers()
        self.wfile.write(self.server.body)


class Web:
    def __init__(self, status: int) -> None:
        """Args:
            status: the HTTP status this loopback web server answers every request with.
        """
        self.server = http.server.ThreadingHTTPServer(("127.0.0.1", 0), _Answer)
        self.server.status, self.server.target, self.server.body, self.server.hits, self.server.pause = status, "", b"", 0, 0.0
        self.port = self.server.server_address[1]
        self.url = f"http://127.0.0.1:{self.port}/"
        threading.Thread(target=self.server.serve_forever, args=(0.02,), daemon=True).start()

    def forward(self, target: str) -> None:
        """Args:
            target: the address the root page sends the asker on to from now on; every other page keeps the status.
        """
        self.server.target = target

    def close(self) -> None:
        self.server.shutdown()
        self.server.server_close()
