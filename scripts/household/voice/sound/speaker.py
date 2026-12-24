from __future__ import annotations

import subprocess
import sys
from array import array
from collections.abc import Callable, Iterable
from pathlib import Path
from threading import Event, Thread

from scripts.household.voice.sound import cards

PIECE = 3200
CLOSING_SECONDS = 10.0
LOOK_SECONDS = 0.05


class SpeakerError(Exception):
    pass


def softer(sound: bytes, volume: float) -> bytes:
    """Args:
        sound: samples of 16 bits, little endian.
        volume: 1 leaves them as they are, 0 is silence.

    Returns:
        The samples at that volume.
    """
    samples = array("h", sound)
    if sys.byteorder == "big":
        samples.byteswap()
    samples = array("h", (int(sample * volume) for sample in samples))
    if sys.byteorder == "big":
        samples.byteswap()
    return samples.tobytes()


def _even(pieces: Iterable[bytes]) -> Iterable[bytes]:
    rest = b""
    for piece in pieces:
        rest += piece
        whole = len(rest) - len(rest) % PIECE
        for start in range(0, whole, PIECE):
            yield rest[start : start + PIECE]
        rest = rest[whole:]
    yield rest[: len(rest) - len(rest) % 2]


class Watcher(Thread):
    def __init__(self, player: subprocess.Popen[bytes], volume: Callable[[], float], stop: Event) -> None:
        """Args:
            player: the program that plays; it ends at once when he has to be silent, also while the next words are not ready.
            volume: answers how loud he may be right now.
            stop: set by another thread to end the sound at once.
        """
        super().__init__(name="speaker", daemon=True)
        self.player = player
        self.volume = volume
        self.stop = stop
        self.silent = False

    def run(self) -> None:
        while self.player.poll() is None:
            if self.stop.is_set() or not self.volume():
                self.silent = not self.stop.is_set()
                self.player.kill()
                return
            self.stop.wait(LOOK_SECONDS)


def _pour(player: subprocess.Popen[bytes], pieces: Iterable[bytes], volume: Callable[[], float]) -> None:
    assert player.stdin is not None
    try:
        for piece in _even(pieces):
            player.stdin.write(softer(piece, volume()))
        player.stdin.close()
        player.wait()
    except BrokenPipeError:
        player.wait(CLOSING_SECONDS)


class Speaker:
    def __init__(self, name: str, asound: Path) -> None:
        """Args:
            name: part of the name of the sound card with the speaker.
            asound: folder where the kernel lists its sound cards.
        """
        self.name = name
        self.asound = asound

    def play(self, rate: int, pieces: Iterable[bytes], volume: Callable[[], float], stop: Event) -> bool:
        """Args:
            rate: samples per second.
            pieces: mono samples of 16 bits, as they become ready.
            volume: answers how loud he may be right now, between 0 and 1; 0 ends the sound.
            stop: set by another thread to end the sound at once.

        Returns:
            False when he had to be silent before the end.

        Raises:
            Missing: the sound card is not plugged in.
            SpeakerError: the player failed.
        """
        card = cards.number(self.name, self.asound)
        if stop.is_set() or not volume():
            return stop.is_set()
        command = ["aplay", "-q", "-D", f"plughw:{card},0", "-t", "raw", "-f", "S16_LE", "-r", str(rate), "-c", "1"]
        player = subprocess.Popen(command, stdin=subprocess.PIPE, stderr=subprocess.PIPE, bufsize=0)
        assert player.stdin is not None and player.stderr is not None
        watcher = Watcher(player, volume, stop)
        watcher.start()
        try:
            _pour(player, pieces, volume)
        finally:
            if player.poll() is None:
                player.kill()
            player.wait()
            watcher.join()
            player.stdin.close()
            ended = watcher.silent or stop.is_set()
            words = b"" if ended else player.stderr.read()
            player.stderr.close()
        if player.returncode and not ended:
            raise SpeakerError(f"the speaker {self.name} failed ({words.decode(errors='replace').splitlines()[:1]})")
        return not watcher.silent
