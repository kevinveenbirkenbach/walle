from __future__ import annotations

from collections.abc import Callable

from scripts.household.voice.config import Listen
from scripts.household.voice.sound.microphone import FRAME_SECONDS

TAIL_SECONDS = 0.3
WORD_SECONDS = 0.3


class Question:
    def __init__(self, before: bytes, listen: Listen, speech: Callable[[bytes], bool]) -> None:
        """Args:
            before: the last sound before the wake word was found, so the wake phrase itself is in it.
            listen: how long to wait.
            speech: tells whether a frame holds speech.
        """
        self.frames = [before]
        self.listen = listen
        self.speech = speech
        self.age = 0.0
        self.quiet = 0.0
        self.spoken = 0.0

    def add(self, frame: bytes) -> bool:
        """Args:
            frame: the next piece of sound.

        Returns:
            True when the question is over: silence after it, no question at all, or the longest time is reached.
        """
        self.frames.append(frame)
        self.age += FRAME_SECONDS
        if self.speech(frame):
            self.quiet = 0.0
            self.spoken += FRAME_SECONDS if self.age > TAIL_SECONDS else 0.0
        else:
            self.quiet += FRAME_SECONDS
        if self.age >= self.listen.question_seconds:
            return True
        asked = self.spoken >= WORD_SECONDS or self.age >= self.listen.wait_seconds
        return asked and self.quiet >= self.listen.silence_seconds

    def sound(self) -> bytes:
        """Returns:
            Everything heard, from the wake phrase to the silence.
        """
        return b"".join(self.frames)
