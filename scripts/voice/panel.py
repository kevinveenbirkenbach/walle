from __future__ import annotations

import subprocess
import threading
from collections.abc import Callable
from pathlib import Path

from scripts.voice.config import NONE, Panel
from scripts.voice.sound import cards

TICK_SECONDS = 0.05
RETRY_SECONDS = 5.0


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
        self.ended = threading.Event()

    def run(self) -> None:
        if self.panel.chip == NONE or self.panel.button < 0:
            return
        command = ["stdbuf", "-oL", "gpiomon", "--chip", self.panel.chip, "--bias", "pull-up", "--edges", "falling"]
        command += ["--debounce-period", "50ms", "--format", "%e", str(self.panel.button)]
        told = False
        while not self.ended.is_set():
            try:
                with subprocess.Popen(command, stdout=subprocess.PIPE, stderr=subprocess.DEVNULL, text=True) as watcher:
                    assert watcher.stdout is not None
                    for _ in watcher.stdout:
                        self.pressed()
            except OSError:
                self.log("gpiomon is missing; run make voice-install again")
            if not told:
                self.log(f"the button on {self.panel.chip} line {self.panel.button} cannot be read; mute by voice and by file still work")
                told = True
            self.ended.wait(RETRY_SECONDS)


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
        self.fault = ""
        self.ended = threading.Event()

    def fitted(self) -> bool:
        """Returns:
            True when the config names a light.
        """
        return self.panel.chip != NONE and self.panel.light >= 0

    def _open(self) -> bool:
        try:
            return cards.recording(cards.number(self.microphone, self.asound), self.asound)
        except cards.Missing:
            return False

    def step(self) -> None:
        if self.lamp is not None and self.lamp.poll() is not None:
            self.fault = f"the light on {self.panel.chip} line {self.panel.light} went out"
            self.lamp = None
        wanted = self._open()
        if wanted and self.lamp is None:
            command = ["gpioset", "--chip", self.panel.chip, f"{self.panel.light}=1"]
            try:
                self.lamp = subprocess.Popen(command, stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
            except OSError:
                self.fault = "gpioset is missing; run make voice-install again"
        elif not wanted and self.lamp is not None:
            self.off()

    def off(self) -> None:
        if self.lamp is not None:
            self.lamp.kill()
            self.lamp.wait()
            self.lamp = None

    def run(self) -> None:
        if not self.fitted():
            return
        try:
            while not self.ended.wait(TICK_SECONDS):
                self.step()
        finally:
            self.off()
