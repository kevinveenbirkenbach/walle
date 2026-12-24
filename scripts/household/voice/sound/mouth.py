from __future__ import annotations

import json
import os
import re
import subprocess
import sys
from collections.abc import Callable, Generator, Iterable
from dataclasses import dataclass
from pathlib import Path
from threading import Event

from scripts.household.voice.config import Voice
from scripts.household.voice.services import Gateway, ServiceError
from scripts.household.voice.sound.speaker import Speaker

MOST = 1500
CHUNK = 4096
LINK = re.compile(r"\[([^\]]*)\]\([^)]*\)|https?://\S+")
MARKS = re.compile(r"[*_`#>|~]+")


def speakable(text: str) -> str:
    """Args:
        text: an answer, maybe with markup.

    Returns:
        The words without markup and addresses, cut after a sentence when it is very long.
    """
    plain = " ".join(MARKS.sub("", LINK.sub(lambda link: link[1] or "", text)).split())
    if len(plain) <= MOST:
        return plain
    end = max(plain.rfind(mark, 0, MOST) for mark in ".!?")
    return plain[: end + 1] if end > 0 else plain[:MOST]


def _piper(model: Path, text: str) -> Generator[bytes]:
    command = [sys.executable, "-m", "piper_tts", "--model", str(model), "--output-raw"]
    process = subprocess.Popen(command, stdin=subprocess.PIPE, stdout=subprocess.PIPE, stderr=subprocess.DEVNULL)
    assert process.stdin is not None and process.stdout is not None
    try:
        process.stdin.write(text.encode() + b"\n")
        process.stdin.close()
        while piece := os.read(process.stdout.fileno(), CHUNK):
            yield piece
        if process.wait():
            raise ServiceError(f"piper could not speak with {model.name}")
    except BrokenPipeError as error:
        raise ServiceError(f"piper ended before it spoke with {model.name}") from error
    finally:
        if process.poll() is None:
            process.kill()
        process.wait()
        process.stdout.close()


def _after(begin: Callable[[], None], pieces: Iterable[bytes]) -> Generator[bytes]:
    coming = iter(pieces)
    first = next(coming, b"")
    begin()
    yield first
    yield from coming


def _rate(model: Path) -> int:
    try:
        return int(json.loads(Path(f"{model}.json").read_text(encoding="utf-8"))["audio"]["sample_rate"])
    except (OSError, ValueError, KeyError, TypeError) as error:
        raise ServiceError(f"the voice {model}.json is missing or broken; run make deploy-voice again") from error


@dataclass(frozen=True)
class Floor:
    """Args:
        volume: answers how loud he may be right now, between 0 and 1; 0 ends the sound.
        stop: set by another thread to be silent at once.
        begin: called once, right before the first sound; it may raise an error of its own, and then nothing is played.
    """

    volume: Callable[[], float]
    stop: Event
    begin: Callable[[], None]


class Mouth:
    def __init__(self, gateway: Gateway, speaker: Speaker) -> None:
        """Args:
            gateway: the speech service behind the model gateway.
            speaker: the sound card that plays.
        """
        self.gateway = gateway
        self.speaker = speaker

    def say(self, text: str, voice: Voice, floor: Floor) -> bool:
        """Args:
            text: words without markup.
            voice: who speaks.
            floor: whether and how loud he may speak.

        Returns:
            False when he had to be silent before the end.

        Raises:
            ServiceError: nobody could turn the words into sound.
            Missing: the speaker is not plugged in.
            SpeakerError: the player failed.
        """
        if voice.engine == "piper":
            model = Path(voice.model)
            pieces = _piper(model, text)
            try:
                return self.speaker.play(_rate(model), _after(floor.begin, pieces), floor.volume, floor.stop)
            finally:
                pieces.close()
        rate, sound = self.gateway.speak(text, voice.model)
        return self.speaker.play(rate, _after(floor.begin, [sound]), floor.volume, floor.stop)
