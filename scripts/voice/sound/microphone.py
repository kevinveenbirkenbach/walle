from __future__ import annotations

import fcntl
import os
import select
import subprocess
from pathlib import Path

from scripts.voice.sound import cards

RATE = 16000
WIDTH = 2
FRAME = 1280
FRAME_BYTES = FRAME * WIDTH
FRAME_SECONDS = FRAME / RATE
PIPE_BYTES = 8192
CARD_MICROSECONDS = 200000


class Microphone:
    def __init__(self, name: str, asound: Path) -> None:
        """Args:
            name: part of the name of the sound card with the microphone.
            asound: folder where the kernel lists its sound cards.
        """
        self.name = name
        self.asound = asound
        self.recorder: subprocess.Popen[bytes] | None = None
        self.rest = b""
        self.behind = 0.0

    def is_open(self) -> bool:
        """Returns:
            True between open and close.
        """
        return self.recorder is not None

    def open(self) -> None:
        """Raises:
            Missing: the sound card is not plugged in.
        """
        card = cards.number(self.name, self.asound)
        command = ["arecord", "-q", "-D", f"plughw:{card},0", "-t", "raw", "-f", "S16_LE", "-r", str(RATE), "-c", "1"]
        command.append(f"--buffer-time={CARD_MICROSECONDS}")
        self.recorder = subprocess.Popen(command, stdin=subprocess.DEVNULL, stdout=subprocess.PIPE, stderr=subprocess.PIPE, bufsize=0)
        assert self.recorder.stdout is not None
        # A pipe holds at least one memory page, and that is 16384 bytes on a Raspberry Pi 5.
        pipe = fcntl.fcntl(self.recorder.stdout, fcntl.F_SETPIPE_SZ, PIPE_BYTES)
        self.behind = (pipe + FRAME_BYTES) / WIDTH / RATE + CARD_MICROSECONDS / 1_000_000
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
        piece = os.read(self.recorder.stdout.fileno(), FRAME_BYTES - len(self.rest))
        if not piece:
            raise cards.Missing(self._last_words())
        self.rest += piece
        if len(self.rest) < FRAME_BYTES:
            return None
        frame, self.rest = self.rest, b""
        return frame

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
