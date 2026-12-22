from __future__ import annotations

import os
import signal
import subprocess
import sys
import threading
import time
from collections.abc import Callable
from dataclasses import dataclass

from scripts.screen import config as settings
from scripts.screen import control as controls
from scripts.screen import reach
from scripts.screen.kiosk import server

FLAGS = (
    "--kiosk",
    "--ozone-platform=wayland",
    "--no-first-run",
    "--no-default-browser-check",
    "--noerrdialogs",
    "--disable-infobars",
    "--hide-crash-restore-bubble",
    "--disable-session-crashed-bubble",
    "--disable-features=Translate,MediaRouter,OptimizationHints,AutofillServerCommunication,NetworkTimeServiceQuerying,PreconnectToSearch,NavigationPredictor,OptimizationGuideModelDownloading",
    "--disable-background-networking",
    "--no-pings",
    "--no-proxy-server",
    "--disable-component-update",
    "--disable-sync",
    "--disable-domain-reliability",
    "--disable-client-side-phishing-detection",
    "--autoplay-policy=no-user-gesture-required",
    "--password-store=basic",
    "--overscroll-history-navigation=0",
    "--disable-pinch",
)
TICK = 0.5
STOP_SECONDS = 3
CHECK_SECONDS = 10
MISSES = 3
STEADY_SECONDS = 10
PAUSES = (0.0, 0.5, 1.0, 2.0, 2.0, 2.0, 4.0, 8.0, 16.0, 30.0)
LOST_SECONDS = 40


def reachable(config: settings.Config, url: str) -> list[str]:
    """Args:
        config: the settings of the screen.
        url: the address the browser opens.

    Returns:
        The hosts the browser may look up: this box alone for the local page, else the host of the address and the hosts of the settings.
    """
    host = settings.host_of(url)
    if host == server.HOST:
        return [host]
    return list(dict.fromkeys([f"[{host}]" if ":" in host else host, *config.hosts]))


def command(config: settings.Config, url: str) -> list[str]:
    """Args:
        config: the settings of the screen.
        url: the address the browser opens.

    Returns:
        The command of the one full-screen browser, which finds no host but the reachable ones.
    """
    rules = " , ".join(["MAP * ~NOTFOUND", *(f"EXCLUDE {host}" for host in reachable(config, url))])
    return [config.browser, *FLAGS, f"--host-resolver-rules={rules}", f"--user-data-dir={config.profile_dir}", *config.browser_flags, url]


def _log(text: str) -> None:
    sys.stdout.write(f"{text}\n")
    sys.stdout.flush()


@dataclass(frozen=True)
class Hands:
    spawn: Callable[[list[str]], subprocess.Popen]
    answers: Callable[[str, int], bool]
    viewers: Callable[[], int]
    clock: Callable[[], float]


class Session:
    def __init__(self, config: settings.Config, hands: Hands) -> None:
        """Args:
            config: the settings of the screen.
            hands: starts the browser, tells whether a web address answers within some seconds, counts the pages that listen to the page server, and answers a steady time in seconds.
        """
        self.config = config
        self.hands = hands
        self.home = f"http://{server.HOST}:{config.port}/"
        self.browser: subprocess.Popen | None = None
        self.url = ""
        self.opened = 0.0
        self.quick = 0
        self.retry_at = 0.0
        self.checked = 0.0
        self.seen = 0.0
        self.misses = 0

    def _target(self, control: controls.Control) -> str:
        remote = {"films": self.config.films_url, "games": self.config.games_url}
        return remote[control.show] if control.show in remote else self.home

    def _to_face(self, text: str) -> None:
        now = time.time()
        until = now + self.config.card_seconds

        def change(control: controls.Control) -> controls.Control:
            if control.show not in controls.REMOTE:
                return control
            return controls.with_card(controls.to_face(control, now), text, "", until)

        controls.update(self.config.run_dir, change)

    def close(self) -> None:
        browser, self.browser = self.browser, None
        if browser is None or browser.poll() is not None:
            return
        browser.terminate()
        try:
            browser.wait(STOP_SECONDS)
        except subprocess.TimeoutExpired:
            browser.kill()
            browser.wait(STOP_SECONDS)

    def _open(self, url: str, now: float) -> None:
        self.close()
        self.browser = self.hands.spawn(command(self.config, url))
        self.url, self.opened, self.checked, self.seen, self.misses = url, now, now, now, 0
        _log(f"browser opens {url}")

    def _died(self, control: controls.Control, now: float) -> None:
        code = self.browser.returncode
        self.browser = None
        self.quick = 1 if now - self.opened >= STEADY_SECONDS else self.quick + 1
        self.retry_at = now + PAUSES[min(self.quick, len(PAUSES)) - 1]
        _log(f"browser ended with {code} on {control.show}; the face comes back")
        self._to_face(f"The {control.show} stopped.")

    def _lost(self, now: float) -> bool:
        if self.url != self.home or self.hands.viewers() > 0:
            self.seen = now
        return now - self.seen >= LOST_SECONDS

    def _watch(self, control: controls.Control, now: float) -> None:
        if control.show not in controls.REMOTE or now - self.checked < CHECK_SECONDS:
            return
        self.checked = now
        self.misses = 0 if self.hands.answers(self.url, self.config.reach_seconds) else self.misses + 1
        if self.misses >= MISSES:
            _log(f"{control.show} stopped answering; the face comes back")
            self._to_face(f"The {control.show} do not answer.")

    def step(self) -> None:
        """Raises:
            ControlError: the control file is missing or malformed.
            OSError: the browser cannot be started or the control file cannot be written.
        """
        now = self.hands.clock()
        control = controls.read(self.config.run_dir)
        if self.browser is not None and self.browser.poll() is not None:
            self._died(control, now)
            return
        target = self._target(control)
        if self.browser is None or target != self.url:
            if now >= self.retry_at:
                self._open(target, now)
        elif self._lost(now):
            _log("the page stopped listening; the browser starts again")
            self._open(target, now)
        else:
            self._watch(control, now)


def _spawn(command_line: list[str]) -> subprocess.Popen:
    return subprocess.Popen(command_line, stdin=subprocess.DEVNULL)


def _loop(config: settings.Config, stop: threading.Event) -> None:
    pages = server.serve(config, time.time)
    session = Session(config, Hands(spawn=_spawn, answers=reach.answers, viewers=lambda: pages.site.viewers, clock=time.monotonic))
    try:
        while not stop.is_set():
            session.step()
            stop.wait(TICK)
    finally:
        session.close()
        server.close(pages)


def main() -> int:
    """Returns:
        0 after a stop signal, 1 after an error; the kiosk unit starts the session again.
    """
    stop = threading.Event()
    for number in (signal.SIGTERM, signal.SIGINT):
        signal.signal(number, lambda *_: stop.set())
    try:
        _loop(settings.from_environment(os.environ), stop)
    except (settings.ConfigError, controls.ControlError, OSError) as error:
        sys.stderr.write(f"walle-screen session: {error}\n")
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main())
