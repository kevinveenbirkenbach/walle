from __future__ import annotations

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
BEFORE_SECONDS = 1.5
WAIT_SECONDS = 0.1
PATIENCE_SECONDS = 3.0
RETRY_SECONDS = 2.0
LIGHT_RETRY_SECONDS = 60.0
PAUSE_SECONDS = 0.2
DOUBT_SECONDS = 0.6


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
        self.before: deque[bytes] = deque(maxlen=int(BEFORE_SECONDS / FRAME_SECONDS))
        self.question: Question | None = None
        self.maybe_mute: float | None = None
        self.turn: Turn | None = None
        self.trouble = ""
        self.next_try = 0.0
        self.last_sound = 0.0
        self.hears = False

    def step(self) -> None:
        """Raises:
            OSError: the state or the mute file cannot be written.
        """
        if self.tools.mute.on() or self.board.guest():
            self._deaf()
        elif not self.senses.microphone.is_open():
            self._try_open()
        else:
            self._hear()
        self.board.put(self._shown())

    def _shown(self) -> str:
        if not self.hears:
            return state.MUTED
        if self.question is not None:
            return state.LISTENING
        return self.turn.state if self.turn is not None else state.IDLE

    def _hush(self) -> None:
        if self.turn is not None:
            self.turn.stop.set()
            self.turn = None

    def close(self) -> None:
        self.senses.microphone.close()
        self.hears = False
        self.before.clear()
        self.question = None
        self.maybe_mute = None
        self._hush()

    def _deaf(self) -> None:
        if self.senses.microphone.is_open():
            self.close()
            self.board.put(state.MUTED)
            self.tools.log("the microphone is closed")
        self.tools.mute.follow()
        self.next_try = 0.0
        time.sleep(WAIT_SECONDS)

    def _try_open(self) -> None:
        self.tools.mute.follow()
        if self.clock() < self.next_try:
            time.sleep(WAIT_SECONDS)
            return
        try:
            self.senses.microphone.open()
        except Missing as error:
            self._lost(str(error))
            return
        self.senses.spotter.forget()
        self.senses.light.fault = ""
        self.last_sound = self.clock()

    def _lost(self, trouble: str) -> None:
        self.close()
        if not self.trouble:
            self.tools.log(f"{trouble}; he is deaf until it is back")
            self.tools.card(self.tools.config.sound.lost)
        self.trouble = trouble
        self.next_try = self.clock() + RETRY_SECONDS

    def _hear(self) -> None:
        try:
            frame = self.senses.microphone.read(WAIT_SECONDS)
        except Missing as error:
            self._lost(str(error))
            return
        if self.senses.light.fault:
            self._lost(self.senses.light.fault)
            self.next_try = self.clock() + LIGHT_RETRY_SECONDS
        elif frame is not None:
            self._found()
            self._listen(frame)
        elif self.clock() - self.last_sound > PATIENCE_SECONDS:
            self._lost(f"the microphone {self.senses.microphone.name} gives no sound")

    def _found(self) -> None:
        self.last_sound = self.clock()
        self.hears = True
        if self.trouble:
            self.trouble = ""
            self.tools.log("the microphone is back")

    def _listen(self, frame: bytes) -> None:
        if self.turn is not None and not self.turn.is_alive():
            self.turn = None
        heard = self.senses.spotter.feed(frame)
        if self.question is not None:
            if heard == MUTE:
                self.maybe_mute = self.question.age
            self._collect(self.question, frame)
        elif heard == MUTE:
            self._mute()
        else:
            self.before.append(frame)
            if heard == WAKE:
                self._hush()
                self.question = Question(b"".join(self.before), self.tools.config.listen, self.senses.new_ear())
                self.before.clear()

    def _mute(self) -> None:
        self.close()
        self.tools.mute.set(True)

    def _collect(self, question: Question, frame: bytes) -> None:
        over = question.add(frame)
        if self.maybe_mute is not None and question.quiet >= PAUSE_SECONDS:
            self._mute()
            return
        if self.maybe_mute is not None and question.age - self.maybe_mute > DOUBT_SECONDS:
            self.maybe_mute = None
        if over:
            self.question = None
            self.turn = Turn(question.sound(), self.tools)
            self.turn.start()
