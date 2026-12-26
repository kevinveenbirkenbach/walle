from __future__ import annotations

import json
import subprocess
import sys
from array import array
from pathlib import Path

from scripts.household.voice.services import to_wave
from scripts.household.voice.sound.microphone import RATE

LOUD = 16000


def _narrow(samples: array[int], rate: int) -> array[int]:
    import numpy

    sound = numpy.asarray(samples, dtype=float)
    size = int(len(sound) * RATE / rate)
    spectrum = numpy.fft.rfft(sound)[: size // 2 + 1]
    narrow = numpy.fft.irfft(spectrum, size)
    return array("h", (narrow / max(1.0, abs(narrow).max()) * LOUD).astype(int).tolist())


def speak(model: Path, speaker: str, text: str) -> bytes:
    """Args:
        model: a piper voice.
        speaker: number of the speaker in that voice.
        text: what to say.

    Returns:
        A WAV file as the microphone would give it.

    Raises:
        CalledProcessError: piper failed.
    """
    command = [sys.executable, "-m", "piper_tts", "--model", str(model), "--speaker", speaker, "--output-raw"]
    raw = subprocess.run(command, input=text.encode() + b"\n", capture_output=True, check=True).stdout
    rate = json.loads(Path(f"{model}.json").read_text(encoding="utf-8"))["audio"]["sample_rate"]
    return to_wave(_narrow(array("h", raw), rate).tobytes())


def main(argv: list[str]) -> int:
    """Args:
        argv: a plan and the folder for the WAV files. Each line of the plan holds group, file name, voice, speaker and text, split by tabs.

    Returns:
        0 when every file is there, 2 when an argument is missing.
    """
    if len(argv) != 2:
        sys.stderr.write("usage: python3 -m tests.household.voice.bench._waves <plan.tsv> <folder>\n")
        return 2
    for line in Path(argv[0]).read_text(encoding="utf-8").splitlines():
        group, name, model, speaker, text = line.split("\t")
        target = Path(argv[1]) / group / f"{name}.wav"
        if not target.exists():
            target.parent.mkdir(parents=True, exist_ok=True)
            target.write_bytes(speak(Path(model), speaker, text))
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
