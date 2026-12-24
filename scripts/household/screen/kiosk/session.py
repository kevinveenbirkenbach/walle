from __future__ import annotations

import subprocess
import sys
import threading
import time
from collections.abc import Callable
from dataclasses import dataclass, replace
from fnmatch import fnmatchcase

from scripts.household.screen import config as settings
from scripts.household.screen import control as controls
from scripts.household.screen import reach, service
from scripts.household.screen.kiosk import keys, server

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
    "--force-webrtc-ip-handling-policy=disable_non_proxied_udp",
    "--webrtc-ip-handling-policy=disable_non_proxied_udp",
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
KEY_SECONDS = 10
SETTLE_SECONDS = 4
STEADY = ("face", "off")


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


def finds(config: settings.Config, url: str, host: str) -> bool:
    """Args:
        config: the settings of the screen.
        url: the address the browser opens.
        host: a host that address may lead to.

    Returns:
        True when the browser that shows the address may look this host up.
    """
    return any(fnmatchcase(host, pattern.strip("[]")) for pattern in reachable(config, url))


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
    ask: Callable[[str, int], Callable[[], bool | None]]
    viewers: Callable[[], int]
    clock: Callable[[], float]
    press: Callable[[list[str]], subprocess.Popen | None]


class Session:
    def __init__(self, config: settings.Config, hands: Hands) -> None:
        """Args:
            config: the settings of the screen.
            hands: starts the browser, asks a web address without waiting (the function it returns answers None while the question runs, then whether the browser will get an answer there within the seconds), counts the pages that listen to the page server, answers a steady time in seconds, and starts the command of the virtual keyboard (it returns the running keyboard, or nothing when it could not start).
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
        self.asked: tuple[str, Callable[[], bool | None]] | None = None
        self.pressed: float | None = None
        self.typing: subprocess.Popen | None = None

    def _target(self, control: controls.Control) -> str:
        remote = {"films": self.config.films_url, "games": self.config.games_url}
        return remote[control.show] if control.show in remote else self.home

    def _to_face(self, text: str, show: str) -> None:
        now = time.time()
        until = now + self.config.card_seconds

        def change(control: controls.Control) -> controls.Control:
            if control.show != show or show in STEADY:
                return control
            return controls.fallen(control, text, now, until)

        controls.update(self.config.run_dir, change)

    def _playing(self) -> str:
        if self.browser is None or self.browser.poll() is not None:
            return ""
        remote = {self.config.games_url: "games", self.config.films_url: "films"}
        return remote[self.url] if self.url in remote else ""

    def _keep(self, failed: str, kept: str) -> None:
        now = time.time()

        def change(control: controls.Control) -> controls.Control:
            return replace(control, show=kept, news=now, keys="") if control.show == failed else control

        controls.update(self.config.run_dir, change)

    def _hush(self) -> None:
        typing, self.typing = self.typing, None
        if typing is not None and typing.poll() is None:
            typing.terminate()

    def _taken(self, at: float) -> None:
        self.pressed = at

        def change(control: controls.Control) -> controls.Control:
            return replace(control, keys="") if control.keys and control.keys_at == at else control

        controls.update(self.config.run_dir, change)

    def close(self) -> None:
        self._hush()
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
        self.url, self.opened, self.checked, self.seen, self.misses, self.asked = url, now, now, now, 0, None
        _log(f"browser opens the page of {settings.host_of(url)}")

    def _died(self, control: controls.Control, now: float) -> None:
        code = self.browser.returncode
        self.browser = None
        self.quick = 1 if now - self.opened >= STEADY_SECONDS else self.quick + 1
        self.retry_at = now + PAUSES[min(self.quick, len(PAUSES)) - 1]
        _log(f"browser ended with {code} on {control.show}; the face comes back")
        if self._target(control) == self.url:
            self._to_face(f"The {control.show} stopped.", control.show)

    def _lost(self, now: float) -> bool:
        if self.url != self.home or self.hands.viewers() > 0:
            self.seen = now
        return now - self.seen >= LOST_SECONDS

    def _heard(self, address: str) -> bool | None:
        if self.asked is None or self.asked[0] != address:
            self.asked = (address, self.hands.ask(address, self.config.reach_seconds))
        answer = self.asked[1]()
        if answer is not None:
            self.asked = None
        return answer

    def _switch(self, control: controls.Control, target: str, now: float) -> None:
        heard = True if target == self.home else self._heard(target)
        if heard:
            self._open(target, now)
        elif heard is False and self._playing():
            _log(f"{control.show} do not answer; the {self._playing()} stay on")
            self._keep(control.show, self._playing())
        elif heard is False:
            _log(f"{control.show} do not answer; the face stays")
            self._to_face(f"The {control.show} do not answer.", control.show)

    def _press(self, control: controls.Control, now: float) -> None:
        if not control.keys or control.keys_at == self.pressed:
            return
        busy = self.typing is not None and self.typing.poll() is None
        if time.time() - control.keys_at > KEY_SECONDS:
            _log("keys that waited too long are dropped")
            self._taken(control.keys_at)
        elif self._playing() == control.show and now - self.opened >= SETTLE_SECONDS and not busy:
            words = control.keys.split(" ")
            _log(f"{len(words)} keys go to the {control.show}")
            self.typing = self.hands.press(keys.command(words))
            self._taken(control.keys_at)

    def _watch(self, control: controls.Control, now: float) -> None:
        if control.show not in controls.REMOTE or (self.asked is None and now - self.checked < CHECK_SECONDS):
            return
        self.checked = now
        heard = self._heard(self.url)
        if heard is None:
            return
        self.misses = 0 if heard else self.misses + 1
        if self.misses >= MISSES:
            _log(f"{control.show} stopped answering; the face comes back")
            self._to_face(f"The {control.show} do not answer.", control.show)

    def step(self) -> None:
        """Raises:
            ControlError: the control file is missing or malformed.
            OSError: the browser cannot be started or the control file cannot be written.
        """
        now = self.hands.clock()
        control = controls.read(self.config.run_dir)
        if self.pressed is None:
            self._taken(control.keys_at)
        if self.browser is not None and self.browser.poll() is not None:
            self._died(control, now)
            return
        target = self._target(control)
        if self.browser is None or target != self.url:
            if now >= self.retry_at:
                self._switch(control, target, now)
        elif self._lost(now):
            _log("the page stopped listening; the browser starts again")
            self._open(target, now)
        else:
            self._press(control, now)
            self._watch(control, now)


def asker(config: settings.Config) -> Callable[[str, int], Callable[[], bool | None]]:
    """Args:
        config: the settings of the screen.

    Returns:
        The question the session asks before it opens a web address and while it shows one. It never waits: its answer is None while the question runs, then True when the browser will get an answer at the end of the way the address sends it, and False when no server answers there or the way leads to a host the browser may not find.
    """

    def ask(url: str, seconds: int) -> Callable[[], bool | None]:
        heard = reach.ask(url, seconds, lambda host: finds(config, url, host))

        def answer() -> bool | None:
            found = heard()
            if found is None:
                return None
            if found[1]:
                _log(f"the page of {settings.host_of(url)} sends the browser on to {found[1]}, which it may not find; add that host to SCREEN_HOSTS")
            return found[0] and not found[1]

        return answer

    return ask


def _spawn(command_line: list[str]) -> subprocess.Popen:
    return subprocess.Popen(command_line, stdin=subprocess.DEVNULL)


def _type(command_line: list[str]) -> subprocess.Popen | None:
    try:
        return subprocess.Popen(command_line, stdin=subprocess.DEVNULL)
    except OSError as error:
        _log(f"the virtual keyboard {command_line[0]} cannot start ({error.strerror}); run make screen-install, which installs it")
        return None


def _loop(config: settings.Config, stop: threading.Event) -> None:
    pages = server.serve(config, time.time)
    session = Session(config, Hands(spawn=_spawn, ask=asker(config), viewers=lambda: pages.site.viewers, clock=time.monotonic, press=_type))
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
    return service.run("session", _loop)


if __name__ == "__main__":
    sys.exit(main())
