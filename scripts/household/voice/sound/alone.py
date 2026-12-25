from __future__ import annotations

import math
import os
import subprocess
from collections.abc import Callable
from pathlib import Path

from scripts.household.voice.state import (
    CLOSED,
    GUARD,
    IDLE,
    MUTED,
    READABLE,
    Board,
    Mute,
    Sign,
)

ALIVE_SECONDS = 1.0
ASK_SECONDS = 5.0
OLD_SECONDS = 10.0
ASKING = "walle has not asked guest mode yet; this takes a few seconds"
NO_GUEST_MODE = "guest mode is not installed, so nobody can say whether guests are here"
NO_ANSWER = "guest mode is on or broken; sudo walle-guest status in the box says which"
STOPPED = "walle-mute.service has stopped, so nobody would obey a mute"
VOICE = "the voice of walle takes over and has not looked yet"


class Sheet(Board):
    by = GUARD

    def __init__(self, run_dir: Path, clock: Callable[[], str], voice: Path) -> None:
        """Args:
            run_dir: folder of the state file every topic reads.
            clock: answers the time in UTC.
            voice: unit file of the voice; while it is there, the voice alone keeps the state file.
        """
        super().__init__(run_dir, clock)
        self.voice = voice
        self.alive = run_dir / GUARD
        self.why = ""

    def is_of_the_voice(self) -> bool:
        return os.path.lexists(self.voice)

    def words(self, state: str) -> dict[str, str]:
        """Args:
            state: the new state.

        Returns:
            What the state file shall say, with the reason when there is one.
        """
        words = super().words(state)
        return {**words, "why": self.why} if self.why else words

    def show_alive(self) -> None:
        """Raises:
            OSError: the folder cannot be written.
        """
        os.close(os.open(self.alive, os.O_WRONLY | os.O_CREAT | os.O_NOFOLLOW | os.O_CLOEXEC, READABLE))
        os.utime(self.alive, follow_symlinks=False)

    def close(self, why: str) -> None:
        """Args:
            why: the reason the household reads.

        Raises:
            OSError: the folder cannot be written.
        """
        self.why = why
        self.put(CLOSED, again=True)


class Guests:
    def __init__(self, command: tuple[str, ...], clock: Callable[[], float]) -> None:
        """Args:
            command: ends with 0 only when guest mode is installed and no guest is here.
            clock: answers seconds that never jump back.
        """
        self.command = command
        self.clock = clock
        self.process: subprocess.Popen[bytes] | None = None
        self.answer = ASKING
        self.asked = -math.inf
        self.good = 0.0

    def refusal(self) -> str:
        """Returns:
            Why nobody may say that no guest is here, or an empty text. An old answer counts as none.
        """
        now = self.clock()
        if self.process is not None:
            self._hear(self.process, now)
        if self.process is None and now - self.asked >= ASK_SECONDS:
            self._ask(now)
        return NO_ANSWER if not self.answer and now - self.good >= OLD_SECONDS else self.answer

    def _hear(self, process: subprocess.Popen[bytes], now: float) -> None:
        code = process.poll()
        if code is not None:
            self.process = None
            self.answer = NO_ANSWER if code else ""
            self.good = self.asked
        elif now - self.asked >= OLD_SECONDS:
            process.kill()

    def _ask(self, now: float) -> None:
        self.asked = now
        try:
            self.process = subprocess.Popen(self.command, stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
        except FileNotFoundError:
            self.answer = NO_GUEST_MODE
        except OSError:
            self.answer = NO_ANSWER

    def end(self) -> None:
        if self.process is not None:
            self.process.kill()
            self.process.wait()


class Keeper:
    def __init__(self, sheet: Sheet, mute: Mute, guests: Guests, log: Callable[[str], None]) -> None:
        """Args:
            sheet: the state file, as long as no voice is installed.
            mute: the mute file and its copy.
            guests: knows whether a guest is here.
            log: takes one line for the journal.
        """
        self.sheet = sheet
        self.mute = mute
        self.guests = guests
        self.log = log
        self.told = ""
        self.showed = -math.inf

    def begin(self) -> None:
        self._try(self._begin)

    def step(self) -> None:
        self._try(self._step)

    def _try(self, work: Callable[[], None]) -> None:
        try:
            work()
            self._tell(self.mute.fault)
        except OSError as error:
            self._tell(f"{self.sheet.path} cannot be kept: {error.strerror}")

    def _begin(self) -> None:
        if not self.sheet.is_of_the_voice():
            self.mute.restore()
            self.sheet.recover()

    def _step(self) -> None:
        if self.sheet.is_of_the_voice():
            self._leave()
        else:
            self.mute.follow()
            self._keep(*self._verdict())

    def end(self) -> None:
        self.guests.end()
        if self.sheet.is_of_the_voice():
            self._leave()
        else:
            self.sheet.close(STOPPED)

    def _verdict(self) -> tuple[str, str]:
        why = self.guests.refusal()
        if self.mute.on():
            return MUTED, ""
        return (CLOSED, why) if why else (IDLE, "")

    def _keep(self, state: str, why: str) -> None:
        if self.sheet.read() != Sign(state, GUARD) or why != self.sheet.why:
            self.sheet.why = why
            self.sheet.put(state, again=True)
        now = self.guests.clock()
        if now - self.showed >= ALIVE_SECONDS:
            self.sheet.show_alive()
            self.showed = now

    def _leave(self) -> None:
        sign = self.sheet.read()
        if sign.by == GUARD and sign.state != CLOSED:
            self.sheet.close(VOICE)
        self.sheet.alive.unlink(missing_ok=True)

    def _tell(self, words: str) -> None:
        if words not in ("", self.told):
            self.log(words)
        self.told = words
