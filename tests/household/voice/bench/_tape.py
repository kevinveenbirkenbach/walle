from __future__ import annotations

import sys
import tempfile
import time
from datetime import datetime
from functools import partial
from pathlib import Path
from typing import Any, cast

from scripts.household.voice.config import NONE, Config, Panel, Voice
from scripts.household.voice.listener import Listener, Senses
from scripts.household.voice.panel import Display, Light
from scripts.household.voice.services import Gateway, Household
from scripts.household.voice.sound.microphone import FRAME_BYTES, PIPE_BYTES, waiting
from scripts.household.voice.state import Board, Mute, now
from scripts.household.voice.turn import Tools
from scripts.household.voice.wake.spotter import Ear, Spotter

PAUSE_SECONDS = 0.02


class Tape:
    def __init__(self, sound: bytes) -> None:
        """Args:
            sound: what the microphone hears, samples of 16 bits.
        """
        self.name = "tape"
        self.frames = [sound[start : start + FRAME_BYTES] for start in range(0, len(sound) - FRAME_BYTES + 1, FRAME_BYTES)]
        self.behind = waiting(PIPE_BYTES)
        self.played = 0
        self.running = False

    def is_open(self) -> bool:
        return self.running

    records = is_open

    def barred(self) -> bool:
        return False

    def open(self) -> None:
        self.running = True

    def close(self) -> None:
        self.running = False

    def read(self, _seconds: float) -> bytes | None:
        """Returns:
            The next 80 ms, or None at the end.
        """
        self.played += 1
        if self.played > len(self.frames):
            time.sleep(PAUSE_SECONDS)
            return None
        return self.frames[self.played - 1]


class Agent:
    def __init__(self) -> None:
        self.asked: list[str] = []

    def ask(self, text: str, _instructions: str, _wanted: object) -> str:
        """Args:
            text: the question that reached him.

        Returns:
            An answer.
        """
        self.asked.append(text)
        return "ja"

    def say(self, _text: str, _voice: Voice, _floor: object) -> bool:
        return True


class Heard:
    def __init__(self) -> None:
        self.found = -1
        self.asked: list[str] = []
        self.muted = False


class Booth:
    def __init__(self, config: Config) -> None:
        """Args:
            config: the settings of the voice service; its light and its screen are left out.
        """
        self.config = config
        self.spotter = Spotter(Path(config.wake.model_dir), Path(config.wake.keywords))
        self.gateway = Gateway(config.speech)

    def play(self, sound: bytes) -> Heard:
        """Args:
            sound: one recording.

        Returns:
            What the listener of the service made of it, from the wake word to the words that reached the agent.
        """
        heard, agent, tape = Heard(), Agent(), Tape(sound)
        with tempfile.TemporaryDirectory() as folder:
            board = Board(Path(folder), now)
            mute = Mute(board, Path(folder))
            nobody = Household(str(Path(folder) / "orders.sock"), time.monotonic)
            tools = Tools(self.config, self.gateway, cast(Any, agent), nobody, cast(Any, agent), mute, _tell, datetime.now)
            light = Light(Panel(chip=NONE, button=-1, light=-1), tape.name, Path(folder))
            display = Display(Panel(chip=tape.name, button=-1, light=0), self.config.screen)
            senses = Senses(cast(Any, tape), self, partial(_ear, self.config), light, display)
            listener = Listener(senses, tools, board, time.monotonic)
            self.heard, self.tape = heard, tape
            while tape.played <= len(tape.frames):
                listener.step()
                if listener.turn is not None:
                    listener.turn.join()
                    listener.turn = None
                if mute.on():
                    break
            heard.asked, heard.muted = agent.asked, mute.on()
        return heard

    @property
    def behind(self) -> float:
        """Returns:
            How many seconds ago the last phrase began.
        """
        return self.spotter.behind

    def forget(self) -> None:
        self.spotter.forget()

    def follow(self, sound: bytes) -> str:
        """Args:
            sound: the wake phrase and what came after it.

        Returns:
            The answer of the real spotter.
        """
        return self.spotter.follow(sound)

    def feed(self, frame: bytes) -> str:
        """Args:
            frame: 80 ms of sound.

        Returns:
            The answer of the real spotter.
        """
        word = self.spotter.feed(frame)
        if word and self.heard.found < 0:
            self.heard.found = self.tape.played
        return word


def _tell(text: str) -> None:
    sys.stderr.write(f"{text}\n")


def _ear(config: Config) -> Any:
    return Ear(Path(config.wake.speech_model)).speech
