from __future__ import annotations

import resource
import sys
import time
import wave
from array import array
from dataclasses import dataclass, field
from pathlib import Path
from statistics import median

from scripts.household.voice import config as settings
from scripts.household.voice.listener import MUTE
from scripts.household.voice.sound.microphone import FRAME_BYTES, FRAME_SECONDS, RATE
from tests.household.voice.bench._tape import Booth

LEAD = bytes(RATE)
TAIL = bytes(RATE * 6)
FLOOR = 655
ENGINE_RESTART_FRAMES = 20
WORDS_ALONE = "alone"


@dataclass
class Row:
    clips: int = 0
    seconds: float = 0.0
    spotted: int = 0
    reached: int = 0
    asked: int = 0
    delays: list[float] = field(default_factory=list)


def _end_of_speech(sound: bytes) -> float:
    loud = [index for index, sample in enumerate(array("h", sound)) if abs(sample) > FLOOR]
    return loud[-1] / RATE


def _group(folder: Path, booth: Booth) -> Row:
    row = Row()
    for index, path in enumerate(sorted(folder.glob("*.wav"))):
        with wave.open(str(path)) as file:
            sound = LEAD + bytes(index % ENGINE_RESTART_FRAMES * FRAME_BYTES) + file.readframes(file.getnframes()) + TAIL
        row.clips += 1
        row.seconds += len(sound) / 2 / RATE
        alone = path.stem.endswith(WORDS_ALONE)
        row.asked += not alone
        heard = booth.play(sound)
        row.spotted += heard.muted if folder.name == MUTE else heard.found >= 0
        row.reached += bool(heard.asked)
        if alone and heard.found >= 0:
            row.delays.append(heard.found * FRAME_SECONDS - _end_of_speech(sound))
        if heard.asked:
            sys.stderr.write(f"{folder.name}/{path.stem}: {heard.asked[0]}\n")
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
    booth = Booth(config)
    print("| Group | Clips | Minutes | Wake word found | Reaches the agent | Delay after the phrase, median |")
    print("| --- | --- | --- | --- | --- | --- |")
    seconds, start = 0.0, time.process_time()
    for folder in sorted(path for path in Path(argv[1]).iterdir() if path.is_dir()):
        row = _group(folder, booth)
        seconds += row.seconds
        delay = f"{median(row.delays):.2f} s" if row.delays else "-"
        print(f"| {folder.name} | {row.clips} | {row.seconds / 60:.1f} | {row.spotted} | {row.reached} of {row.asked} | {delay} |")
    share = (time.process_time() - start) / seconds
    print(f"\nCPU while waiting: {share:.1%} of one core. Memory: {resource.getrusage(resource.RUSAGE_SELF).ru_maxrss / 1024:.0f} MiB.")
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
