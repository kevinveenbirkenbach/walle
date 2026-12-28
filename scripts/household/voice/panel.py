from __future__ import annotations

import math
import subprocess
import threading
import time
from collections.abc import Callable
from pathlib import Path

from scripts.household.voice.config import NONE, Panel, Screen
from scripts.household.voice.sound import cards
from scripts.household.voice.sound.microphone import WITH_ME

TICK_SECONDS = 0.05
RETRY_SECONDS = 5.0
SIGHT_SECONDS = 2.0
LONGEST_SECONDS = 6.0
LINE_SECONDS = 2.0


class Button(threading.Thread):
    def __init__(self, panel: Panel, pressed: Callable[[], None], log: Callable[[str], None]) -> None:
        """Args:
            panel: the table [panel] of the config; without a chip there is no button.
            pressed: called once for each press.
            log: takes one line for the operator.
        """
        super().__init__(name="button", daemon=True)
        self.panel = panel
        self.pressed = pressed
        self.log = log
        self.watcher: subprocess.Popen[str] | None = None
        self.lock = threading.Lock()
        self.ended = threading.Event()

    def run(self) -> None:
        if self.panel.chip == NONE or self.panel.button < 0:
            return
        told = False
        while not self.ended.is_set():
            try:
                self._watch()
                trouble = "gpiomon ended"
            except OSError as error:
                trouble = f"{error.filename}: {error.strerror}"
            if not told and not self.ended.is_set():
                self.log(f"the button on {self.panel.chip} line {self.panel.button} cannot be read ({trouble}); mute by voice and by file still work")
                told = True
            self.ended.wait(RETRY_SECONDS)

    def _watch(self) -> None:
        command = ["stdbuf", "-oL", "gpiomon", "--chip", self.panel.chip, "--bias", "pull-up", "--edges", "falling"]
        command += ["--debounce-period", "50ms", "--format", "%e", str(self.panel.button)]
        with self.lock:
            if self.ended.is_set():
                return
            self.watcher = subprocess.Popen(command, stdout=subprocess.PIPE, stderr=subprocess.DEVNULL, text=True)
        with self.watcher as watcher:
            assert watcher.stdout is not None
            for _ in watcher.stdout:
                self.pressed()

    def end(self) -> None:
        with self.lock:
            self.ended.set()
            if self.watcher is not None:
                self.watcher.kill()


class Unwatched(Exception):
    pass


class Light(threading.Thread):
    def __init__(self, panel: Panel, microphone: str, asound: Path) -> None:
        """Args:
            panel: the table [panel] of the config; without a chip there is no light.
            microphone: part of the name of the sound card with the microphone.
            asound: folder where the kernel says which microphone is open.
        """
        super().__init__(name="light", daemon=True)
        self.panel = panel
        self.microphone = microphone
        self.asound = asound
        self.lamp: subprocess.Popen[bytes] | None = None
        self.since = 0.0
        self.fault = ""
        self.lock = threading.Lock()
        self.ended = threading.Event()

    def fitted(self) -> bool:
        """Returns:
            True when the config names a light.
        """
        return self.panel.chip != NONE and self.panel.light >= 0

    def watch(self) -> None:
        """Raises:
            Unwatched: the thread that switches the light ended before its time.
        """
        if self.fitted() and not self.is_alive():
            raise Unwatched("nobody switches the light any more, so the service has to start again")

    def ready(self) -> bool:
        """Returns:
            True when the light can be switched, or when there is none; else fault says why.
        """
        if not self.fitted():
            return True
        with self.lock:
            self.fault = ""
            if self.lamp is None or self.lamp.poll() is not None:
                self._dark()
            return not self.fault

    def burning(self) -> float:
        """Returns:
            Seconds since the light went on, 0 while it is dark; endless when there is none.
        """
        lamp, since = self.lamp, self.since
        if not self.fitted():
            return math.inf
        return time.monotonic() - since if lamp is not None and lamp.poll() is None else 0.0

    def _open(self) -> bool:
        try:
            return any(cards.recording(card, self.asound) for card in cards.numbers(self.microphone, self.asound))
        except cards.Unknown:
            return True
        except cards.Missing:
            return False

    def step(self) -> None:
        with self.lock:
            if self.lamp is not None and self.lamp.poll() is not None:
                self.fault = f"the light on {self.panel.chip} line {self.panel.light} went out"
                self.lamp = None
            wanted = self._open()
            if wanted and self.lamp is None:
                self._burn()
            elif not wanted and self.lamp is not None:
                self._off()

    def _burn(self) -> None:
        command = [*WITH_ME, "gpioset", "--chip", self.panel.chip, f"{self.panel.light}=1"]
        try:
            lamp = subprocess.Popen(command, stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
            self.since, self.lamp = time.monotonic(), lamp
        except OSError as error:
            self.fault = f"the light cannot be switched ({error.filename}: {error.strerror})"

    def _dark(self) -> None:
        command = ["gpioset", "--chip", self.panel.chip, "-t", "0", f"{self.panel.light}=0"]
        try:
            subprocess.run(command, stdin=subprocess.DEVNULL, capture_output=True, timeout=LINE_SECONDS, check=True)
        except (OSError, subprocess.SubprocessError) as error:
            self.fault = f"the light on {self.panel.chip} line {self.panel.light} cannot be switched off ({type(error).__name__})"

    def _off(self) -> None:
        if self.lamp is not None:
            self.lamp.kill()
            self.lamp.wait()
            self.lamp = None
        self._dark()

    def off(self) -> None:
        if self.fitted():
            with self.lock:
                self._off()

    def run(self) -> None:
        if not self.fitted():
            return
        while not self.ended.wait(TICK_SECONDS):
            self.step()

    def end(self) -> None:
        self.ended.set()
        if self.is_alive():
            self.join(LINE_SECONDS * 2)
        self.off()


class Display(threading.Thread):
    def __init__(self, panel: Panel, screen: Screen) -> None:
        """Args:
            panel: the table [panel] of the config; with a light nobody needs the screen.
            screen: the table [screen] of the config.
        """
        super().__init__(name="display", daemon=True)
        self.needed = panel.chip == NONE or panel.light < 0
        self.screen = screen
        self.looked = False
        self.last = -LONGEST_SECONDS
        self.ended = threading.Event()

    def watch(self) -> None:
        """Raises:
            Unwatched: the thread that looks at the screen ended before its time.
        """
        if self.needed and not self.is_alive():
            raise Unwatched("nobody looks at the screen any more, so the service has to start again")

    def sees(self) -> bool:
        """Returns:
            True while somebody in the room can see the sign on the screen, or when a light is fitted.
        """
        return not self.needed or time.monotonic() - self.last < LONGEST_SECONDS

    def step(self) -> None:
        asked = time.monotonic()
        try:
            answer = subprocess.run(self.screen.seen, stdin=subprocess.DEVNULL, capture_output=True, timeout=LINE_SECONDS, check=False)
            seen = answer.returncode == 0
        except (OSError, subprocess.SubprocessError):
            seen = False
        self.last = asked if seen else -LONGEST_SECONDS
        self.looked = True

    def run(self) -> None:
        while self.needed and not self.ended.is_set():
            self.step()
            self.ended.wait(SIGHT_SECONDS)

    def end(self) -> None:
        self.ended.set()
