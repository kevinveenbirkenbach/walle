from __future__ import annotations

import fcntl
import os
import select
import stat
import subprocess
from array import array
from pathlib import Path

from scripts.voice.sound import cards

RATE = 16000
WIDTH = 2
FRAME = 1280
FRAME_BYTES = FRAME * WIDTH
FRAME_SECONDS = FRAME / RATE
RAW_WIDTH = 4
RAW_BYTES = FRAME * RAW_WIDTH
# Exception: a pipe holds at least one memory page. That is 16384 bytes on a Raspberry Pi 5, a quarter of a second with samples of 32 bits.
PIPE_BYTES = 16384
CARD_MICROSECONDS = 200000
WITH_ME = ["setpriv", "--pdeathsig", "KILL"]


def waiting(pipe: int) -> float:
    """Args:
        pipe: bytes that fit into the pipe of the recorder.

    Returns:
        Seconds of sound that can wait outside the list of the listener: in the pipe, in one half read frame and in the sound card.
    """
    return (pipe + RAW_BYTES) / RAW_WIDTH / RATE + CARD_MICROSECONDS / 1_000_000


def upper(raw: bytes) -> bytes:
    """Args:
        raw: samples of 32 bits, little endian.

    Returns:
        Their upper 16 bits.
    """
    return array("H", raw)[1::2].tobytes()


class Microphone:
    def __init__(self, name: str, asound: Path, devices: Path) -> None:
        """Args:
            name: part of the name of the sound card with the microphone.
            asound: folder where the kernel lists its sound cards.
            devices: folder with the device files of the sound cards.
        """
        self.name = name
        self.asound = asound
        self.devices = devices
        self.recorder: subprocess.Popen[bytes] | None = None
        self.rest = b""
        self.card = -1
        self.behind = 0.0

    def is_open(self) -> bool:
        """Returns:
            True between open and close.
        """
        return self.recorder is not None

    def barred(self) -> bool:
        """Returns:
            True while the guard of the mute file lets nobody open the device.
        """
        try:
            node = self.devices / f"pcmC{cards.number(self.name, self.asound)}D0c"
            return not stat.S_IMODE(node.stat().st_mode)
        except (OSError, cards.Missing):
            return False

    def records(self) -> bool:
        """Returns:
            True while the recorder runs and the kernel says that the device is open.
        """
        if self.recorder is None or self.recorder.poll() is not None:
            return False
        return cards.recording(self.card, self.asound)

    def open(self) -> None:
        """Raises:
            Missing: the sound card is not plugged in.
        """
        self.card = cards.number(self.name, self.asound)
        command = [*WITH_ME, "arecord", "-q", "-D", f"plughw:{self.card},0", "-t", "raw", "-f", "S32_LE", "-r", str(RATE), "-c", "1"]
        command.append(f"--buffer-time={CARD_MICROSECONDS}")
        self.recorder = subprocess.Popen(command, stdin=subprocess.DEVNULL, stdout=subprocess.PIPE, stderr=subprocess.PIPE, bufsize=0)
        assert self.recorder.stdout is not None
        pipe = fcntl.fcntl(self.recorder.stdout, fcntl.F_SETPIPE_SZ, PIPE_BYTES)
        self.behind = waiting(pipe)
        self.rest = b""

    def read(self, seconds: float) -> bytes | None:
        """Args:
            seconds: how long to wait for sound.

        Returns:
            One frame of 80 ms, or None when none arrived in time.

        Raises:
            Missing: the recorder ended, for example because the plug was pulled.
        """
        if self.recorder is None or self.recorder.stdout is None:
            raise cards.Missing("the microphone is closed")
        if not select.select([self.recorder.stdout], [], [], seconds)[0]:
            return None
        piece = os.read(self.recorder.stdout.fileno(), RAW_BYTES - len(self.rest))
        if not piece:
            raise cards.Missing(self._last_words())
        self.rest += piece
        if len(self.rest) < RAW_BYTES:
            return None
        frame, self.rest = self.rest, b""
        return upper(frame)

    def _last_words(self) -> str:
        assert self.recorder is not None and self.recorder.stderr is not None
        ready = select.select([self.recorder.stderr], [], [], 0.2)[0]
        words = os.read(self.recorder.stderr.fileno(), 500).decode(errors="replace").split("\n")[0] if ready else ""
        return f"the microphone {self.name} stopped" + (f" ({words})" if words else "")

    def close(self) -> None:
        if self.recorder is None:
            return
        self.recorder.kill()
        self.recorder.wait()
        for pipe in (self.recorder.stdout, self.recorder.stderr):
            if pipe is not None:
                pipe.close()
        self.recorder = None
        self.rest = b""
