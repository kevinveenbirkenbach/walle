from __future__ import annotations

import threading
import time
from array import array
from collections import deque
from collections.abc import Callable
from dataclasses import dataclass
from typing import Protocol

from scripts.household.voice import state
from scripts.household.voice.panel import Display, Light
from scripts.household.voice.sound.cards import Missing
from scripts.household.voice.sound.microphone import FRAME_SECONDS, RATE, Microphone
from scripts.household.voice.turn import Tools, Turn
from scripts.household.voice.wake.question import Question

WAKE, MUTE = "wake", "mute"
MEMORY_SECONDS = 2.0
ONSET_SECONDS = 0.5
GAP = RATE // 50
WAIT_SECONDS = 0.1
PATIENCE_SECONDS = 3.0
RETRY_SECONDS = 2.0
SILENT_RETRY_SECONDS = 10.0
SIGN_RETRY_SECONDS = 10.0
LIGHT_RETRY_SECONDS = 5.0
DARK_SECONDS = 1.0
BARRED_SECONDS = 3.0


def kept(waiting: float) -> int:
    """Args:
        waiting: seconds of sound that can wait outside the list.

    Returns:
        How many frames the list may hold.
    """
    return int((MEMORY_SECONDS - waiting) / FRAME_SECONDS)


def since_wake(before: bytes, behind: float) -> bytes:
    """Args:
        before: the last sound, up to the moment when the wake phrase was found.
        behind: how many seconds before that moment the phrase began.

    Returns:
        Only the wake phrase: the engine may find its first sound late, so the cut lies in the quietest moment of the half second before.
    """
    heard = array("h", before)
    late = max(0, len(heard) - int(behind * RATE))
    early = max(0, late - int(ONSET_SECONDS * RATE))
    gaps = {start: sum(map(abs, heard[start : start + GAP])) for start in range(early, late + 1, GAP)}
    return heard[min(gaps, key=lambda start: (gaps[start], -start)) :].tobytes()


class Spotting(Protocol):
    behind: float

    def feed(self, frame: bytes) -> str: ...

    def follow(self, sound: bytes) -> str: ...

    def forget(self) -> None: ...


@dataclass(frozen=True)
class Senses:
    microphone: Microphone
    spotter: Spotting
    new_ear: Callable[[], Callable[[bytes], bool]]
    light: Light
    display: Display


class Listener:
    def __init__(self, senses: Senses, tools: Tools, board: state.Board, clock: Callable[[], float]) -> None:
        """Args:
            senses: microphone, wake word, speech detection and light.
            tools: everything a turn needs.
            board: the state file.
            clock: answers seconds that never jump back.
        """
        self.senses = senses
        self.tools = tools
        self.board = board
        self.clock = clock
        self.before: deque[bytes] = deque()
        self.question: Question | None = None
        self.turn: Turn | None = None
        self.trouble = ""
        self.next_try = 0.0
        self.last_sound = 0.0
        self.last_light = 0.0
        self.last_bar = 0.0
        self.last_sign = 0.0
        self.told = ""
        self.hears = False

    def step(self) -> None:
        """Raises:
            Unwatched: the light can no longer be trusted.
        """
        self.senses.light.watch()
        self.senses.display.watch()
        self._keep_mute()
        if self.tools.mute.bars():
            self._deaf()
        elif not self.senses.microphone.is_open():
            self._try_open()
        else:
            self._hear()
        self._show(self._shown())

    def _show(self, word: str) -> None:
        display = self.senses.display
        again = display.needed and self.senses.microphone.is_open() and self._unseen() >= self.tools.config.screen.dark_seconds / 2
        try:
            if self.board.put(word, again):
                self.last_sign = self.clock()
        except OSError as error:
            if word != state.MUTED:
                self._no_sign(error)

    def _unseen(self) -> float:
        return self.clock() - self.last_sign

    def _dark(self) -> str:
        display = self.senses.display
        if self.senses.light.fault:
            return self.senses.light.fault
        if not display.sees():
            return "no light is fitted and no screen shows when he hears"
        if display.needed and self._unseen() >= self.tools.config.screen.dark_seconds:
            return "no light is fitted and the screen went dark"
        return ""

    def _no_sign(self, error: OSError) -> None:
        self._lost(f"the state cannot be shown ({self.board.path}: {error.strerror})", SIGN_RETRY_SECONDS)

    def _shown(self) -> str:
        if not self.hears:
            waited = self.clock() - self.last_sound > WAIT_SECONDS
            return state.IDLE if waited and self.senses.microphone.records() else state.MUTED
        if self.question is not None:
            return state.LISTENING
        return self.turn.state if self.turn is not None else state.IDLE

    def _hush(self) -> None:
        if self.turn is not None:
            self.turn.stop.set()
            self.turn = None

    def close(self) -> None:
        self._shut()
        self._hush()

    def _shut(self) -> None:
        self.senses.microphone.close()
        self.hears = False
        self.before.clear()
        self.question = None
        self._show(state.MUTED)

    def _keep_mute(self) -> None:
        self.tools.mute.follow()
        if self.tools.mute.fault not in ("", self.told):
            self.tools.log(self.tools.mute.fault)
        self.told = self.tools.mute.fault

    def _deaf(self) -> None:
        if self.turn is not None and not self.turn.begun:
            self._hush()
        if self.senses.microphone.is_open():
            self._shut()
            unreadable = self.board.read().state == state.UNREADABLE
            self.tools.log(f"{self.board.path} cannot be read, so he stays deaf until walle-voice unmute" if unreadable else "the microphone is closed")
        self.next_try = 0.0
        self.last_bar = self.clock()
        time.sleep(WAIT_SECONDS)

    def _try_open(self) -> None:
        barred, display = self.senses.microphone.barred(), self.senses.display
        waits = barred and self.clock() - self.last_bar < BARRED_SECONDS
        if self.clock() < self.next_try or waits or (display.needed and not display.looked):
            time.sleep(WAIT_SECONDS)
        elif barred:
            self._lost("nobody may open the microphone although he is not muted; look at walle-mute.service", RETRY_SECONDS)
        elif not self.senses.light.ready() or not display.sees():
            self._lost(self._dark(), LIGHT_RETRY_SECONDS)
        else:
            self._open()

    def _open(self) -> None:
        try:
            self.board.try_write()
            if self.senses.display.needed and self.board.put(state.MUTED, again=True):
                self.last_sign = self.clock()
            self.senses.microphone.open()
        except Missing as error:
            self._lost(str(error), RETRY_SECONDS)
            return
        except OSError as error:
            self._no_sign(error)
            return
        self.senses.spotter.forget()
        self.before = deque(maxlen=kept(self.senses.microphone.behind))
        self.last_sound = self.last_light = self.clock()

    def _lost(self, trouble: str, wait: float) -> None:
        self._shut()
        if not self.trouble:
            self.tools.log(f"{trouble}; he is deaf until it is back")
            threading.Thread(target=self.tools.card, args=(self.tools.config.sound.lost,), daemon=True).start()
        self.trouble = trouble
        self.next_try = self.clock() + wait

    def _hear(self) -> None:
        try:
            burning, frame = self.senses.light.burning(), self.senses.microphone.read(WAIT_SECONDS)
        except Missing as error:
            self._lost(str(error), RETRY_SECONDS)
            return
        if self.tools.mute.bars():
            self._deaf()
        elif self._dark():
            self._lost(self._dark(), LIGHT_RETRY_SECONDS)
        elif not burning:
            if self.clock() - self.last_light > DARK_SECONDS:
                self._lost("the microphone is open, but its light does not burn", LIGHT_RETRY_SECONDS)
        elif frame is not None:
            self._found()
            if burning > self.senses.microphone.behind:
                self._listen(frame)
        elif self.clock() - self.last_sound > PATIENCE_SECONDS:
            self._lost(f"the microphone {self.senses.microphone.name} gives no sound", SILENT_RETRY_SECONDS if self.trouble else RETRY_SECONDS)

    def _found(self) -> None:
        self.last_sound = self.last_light = self.clock()
        self.hears = True
        if self.trouble:
            self.trouble = ""
            self.tools.log("he hears again")

    def _listen(self, frame: bytes) -> None:
        if self.turn is not None and not self.turn.is_alive():
            self.turn = None
        heard = self.senses.spotter.feed(frame)
        if heard == MUTE:
            self._told_to_mute()
        elif self.question is not None:
            self._collect(self.question, frame)
        else:
            self.before.append(frame)
            if heard == WAKE:
                self._hush()
                self._ask(since_wake(b"".join(self.before), self.senses.spotter.behind))

    def _told_to_mute(self) -> None:
        self.close()
        self.tools.mute.close()

    def _ask(self, start: bytes) -> None:
        self.before.clear()
        self.question = Question(start, self.tools.config.listen, self.senses.new_ear())
        if self.senses.spotter.follow(start) == MUTE:
            self._told_to_mute()

    def _collect(self, question: Question, frame: bytes) -> None:
        if question.add(frame):
            self.senses.spotter.forget()
            self.question = None
            self.turn = Turn(question.sound(), self.tools)
            self.turn.start()
