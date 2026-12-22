from __future__ import annotations

import resource
import sys
import time
import wave
from dataclasses import dataclass, field
from pathlib import Path
from statistics import median

from scripts.voice import config as settings
from scripts.voice import phrase
from scripts.voice.listener import MUTE, WAKE, kept
from scripts.voice.services import Gateway
from scripts.voice.sound.microphone import FRAME_BYTES, PIPE_BYTES, RATE, WIDTH, waiting
from scripts.voice.wake.spotter import Spotter, samples

LEAD = bytes(RATE)
TAIL = bytes(RATE * 3)
FLOOR = 0.02
ENGINE_RESTART_FRAMES = 20
WORDS_ALONE = "alone"


@dataclass
class Row:
    clips: int = 0
    seconds: float = 0.0
    spotted: int = 0
    confirmed: int = 0
    asked: int = 0
    delays: list[float] = field(default_factory=list)


def _end_of_speech(sound: bytes) -> float:
    loud = [index for index, sample in enumerate(samples(sound)) if abs(sample) > FLOOR]
    return loud[-1] / RATE


def _spot(spotter: Spotter, sound: bytes, word: str) -> int | None:
    spotter.forget()
    for start in range(0, len(sound) - FRAME_BYTES + 1, FRAME_BYTES):
        if spotter.feed(sound[start : start + FRAME_BYTES]) == word:
            return start + FRAME_BYTES
    return None


def _question(sound: bytes, found: int, silence: float) -> bytes:
    end = int((_end_of_speech(sound) + silence) * RATE) * WIDTH
    return sound[max(0, found - kept(waiting(PIPE_BYTES)) * FRAME_BYTES) : max(end, found)]


def _group(folder: Path, spotter: Spotter, gateway: Gateway, silence: float) -> Row:
    row = Row()
    word = folder.name if folder.name == MUTE else WAKE
    for index, path in enumerate(sorted(folder.glob("*.wav"))):
        with wave.open(str(path)) as file:
            sound = LEAD + bytes(index % ENGINE_RESTART_FRAMES * FRAME_BYTES) + file.readframes(file.getnframes()) + TAIL
        row.clips += 1
        row.seconds += len(sound) / 2 / RATE
        alone = path.stem.endswith(WORDS_ALONE)
        row.asked += not alone
        found = _spot(spotter, sound, word)
        if found is None:
            continue
        row.spotted += 1
        if alone:
            row.delays.append(found / WIDTH / RATE - _end_of_speech(sound))
            continue
        heard = gateway.hear(_question(sound, found, silence))
        row.confirmed += phrase.request(heard.text) is not None
    return row


def main(argv: list[str]) -> int:
    """Args:
        argv: the config of the voice service and a folder with one folder of WAV files per group.

    Returns:
        0 after the table is printed, 2 when an argument is missing.
    """
    if len(argv) != 2 or not all(argv):
        sys.stderr.write("usage: make voice-bench CONFIG=<voice.toml> WAVES=<folder with one folder of WAV files per group>\n")
        return 2
    config = settings.load(Path(argv[0]))
    spotter = Spotter(Path(config.wake.model_dir), Path(config.wake.keywords))
    gateway = Gateway(config.speech)
    print("| Group | Clips | Minutes | Wake word found | Reaches the agent | Delay after the phrase, median |")
    print("| --- | --- | --- | --- | --- | --- |")
    seconds, start = 0.0, time.process_time()
    for folder in sorted(path for path in Path(argv[1]).iterdir() if path.is_dir()):
        row = _group(folder, spotter, gateway, config.listen.silence_seconds)
        seconds += row.seconds
        delay = f"{median(row.delays):.2f} s" if row.delays else "-"
        print(f"| {folder.name} | {row.clips} | {row.seconds / 60:.1f} | {row.spotted} | {row.confirmed} of {row.asked} | {delay} |")
    share = (time.process_time() - start) / seconds
    print(f"\nCPU while waiting: {share:.1%} of one core. Memory: {resource.getrusage(resource.RUSAGE_SELF).ru_maxrss / 1024:.0f} MiB.")
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
