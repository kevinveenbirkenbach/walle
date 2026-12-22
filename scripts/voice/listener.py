from __future__ import annotations

import threading
import time
from collections import deque
from collections.abc import Callable
from dataclasses import dataclass
from typing import Protocol

from scripts.voice import state
from scripts.voice.panel import Light
from scripts.voice.sound.cards import Missing
from scripts.voice.sound.microphone import FRAME_SECONDS, Microphone
from scripts.voice.turn import Tools, Turn
from scripts.voice.wake.question import Question

WAKE, MUTE = "wake", "mute"
MEMORY_SECONDS = 2.0
WAIT_SECONDS = 0.1
PATIENCE_SECONDS = 3.0
RETRY_SECONDS = 2.0
SILENT_RETRY_SECONDS = 10.0
SIGN_RETRY_SECONDS = 10.0
LIGHT_RETRY_SECONDS = 60.0


def kept(waiting: float) -> int:
    """Args:
        waiting: seconds of sound that can wait outside the list.

    Returns:
        How many frames the list may hold, so that never more than MEMORY_SECONDS exist.
    """
    return int((MEMORY_SECONDS - waiting) / FRAME_SECONDS)


class Spotting(Protocol):
    def feed(self, frame: bytes) -> str: ...

    def forget(self) -> None: ...


@dataclass(frozen=True)
class Senses:
    microphone: Microphone
    spotter: Spotting
    new_ear: Callable[[], Callable[[bytes], bool]]
    light: Light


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
        self.hears = False

    def step(self) -> None:
        """Raises:
            OSError: the mute file cannot be written.
            Unwatched: the light can no longer be trusted.
        """
        self.senses.light.watch()
        if self.tools.mute.on() or self.board.guest():
            self._deaf()
        elif not self.senses.microphone.is_open():
            self._try_open()
        else:
            self._hear()
        self._show(self._shown())

    def _show(self, word: str) -> None:
        try:
            self.board.put(word)
        except OSError as error:
            if word != state.MUTED:
                self._no_sign(error)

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
        known = self.tools.mute.fault
        self.tools.mute.follow()
        if self.tools.mute.fault and not known:
            self.tools.log(self.tools.mute.fault)

    def _deaf(self) -> None:
        if self.senses.microphone.is_open():
            self._shut()
            unreadable = self.board.read().state == state.UNREADABLE
            self.tools.log(f"{self.board.path} cannot be read, so he stays deaf until walle-voice unmute" if unreadable else "the microphone is closed")
        self._keep_mute()
        self.next_try = 0.0
        time.sleep(WAIT_SECONDS)

    def _try_open(self) -> None:
        self._keep_mute()
        if self.clock() < self.next_try:
            time.sleep(WAIT_SECONDS)
            return
        if not self.senses.light.ready():
            self._lost(self.senses.light.fault, LIGHT_RETRY_SECONDS)
            return
        try:
            self.board.try_write()
            self.senses.microphone.open()
        except Missing as error:
            self._lost(str(error), RETRY_SECONDS)
            return
        except OSError as error:
            self._no_sign(error)
            return
        self.senses.spotter.forget()
        self.before = deque(maxlen=kept(self.senses.microphone.behind))
        self.last_sound = self.clock()

    def _lost(self, trouble: str, wait: float) -> None:
        self._shut()
        if not self.trouble:
            self.tools.log(f"{trouble}; he is deaf until it is back")
            threading.Thread(target=self.tools.card, args=(self.tools.config.sound.lost,), daemon=True).start()
        self.trouble = trouble
        self.next_try = self.clock() + wait

    def _hear(self) -> None:
        try:
            frame = self.senses.microphone.read(WAIT_SECONDS)
        except Missing as error:
            self._lost(str(error), RETRY_SECONDS)
            return
        if self.senses.light.fault:
            self._lost(self.senses.light.fault, LIGHT_RETRY_SECONDS)
        elif frame is not None:
            self._found()
            self._listen(frame)
        elif self.clock() - self.last_sound > PATIENCE_SECONDS:
            self._lost(f"the microphone {self.senses.microphone.name} gives no sound", SILENT_RETRY_SECONDS if self.trouble else RETRY_SECONDS)

    def _found(self) -> None:
        self.last_sound = self.clock()
        self.hears = True
        if self.trouble:
            self.trouble = ""
            self.tools.log("he hears again")

    def _listen(self, frame: bytes) -> None:
        if self.turn is not None and not self.turn.is_alive():
            self.turn = None
        heard = self.senses.spotter.feed(frame)
        if heard == MUTE:
            self.close()
            self.tools.mute.close()
        elif self.question is not None:
            self._collect(self.question, frame)
        else:
            self.before.append(frame)
            if heard == WAKE:
                self._hush()
                self.question = Question(b"".join(self.before), self.tools.config.listen, self.senses.new_ear())
                self.before.clear()

    def _collect(self, question: Question, frame: bytes) -> None:
        if question.add(frame):
            self.question = None
            self.turn = Turn(question.sound(), self.tools)
            self.turn.start()
