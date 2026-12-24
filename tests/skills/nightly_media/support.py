import contextlib
import io
import shutil
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

import nightly

from . import SKILL

TEMPLATE = SKILL / "templates" / "living-room.svg"
DAY = "2020-02-29"
NAMES = ("Quillon", "Zéphyra Wrenfield", "Tamsin")
WORDS = ("10", "40")
SECONDS = ("2", "4")
TITLE = "The Patient Lamp"
BODY = "The lamp waited in the quiet room and it did not mind the dark at all."
PROGRAM = [sys.executable, "-B", str(SKILL / "scripts" / "nightly.py")]
PATIENCE_SECONDS = 5
NEEDS_FFMPEG = unittest.skipUnless(shutil.which("ffmpeg"), "ffmpeg is not installed")


def step(*arguments):
    """Args:
        arguments: the command line of one step.

    Returns:
        The exit code, the standard output and the standard error.
    """
    output, errors = io.StringIO(), io.StringIO()
    with contextlib.redirect_stdout(output), contextlib.redirect_stderr(errors):
        code = nightly.main([str(argument) for argument in arguments])
    return code, output.getvalue(), errors.getvalue()


def run_alone(*arguments):
    """Args:
        arguments: the command line of one step.

    Returns:
        The exit code and the standard error of a process of its own.

    Raises:
        TimeoutExpired: the step does not end in a few seconds.
    """
    done = subprocess.run(
        [*PROGRAM, *map(str, arguments)],
        capture_output=True,
        check=False,
        text=True,
        timeout=PATIENCE_SECONDS,
    )
    return done.returncode, done.stderr


def tone(path, seconds, channels):
    """Args:
        path: path of the new sound file.
        seconds: its length.
        channels: its number of channels.

    Returns:
        The same path.
    """
    source = f"sine=frequency=220:duration={seconds}"
    command = ["ffmpeg", "-v", "error", "-y", "-f", "lavfi", "-i", source]
    encoding = ["-ac", str(channels), "-ar", "48000", "-c:a", "libopus", "-f", "ogg"]
    subprocess.run([*command, *encoding, str(path)], check=True)
    return path


class NightCase(unittest.TestCase):
    def setUp(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.base = Path(folder.name)
        self.names = self.base / "names.txt"
        self.names.write_text("\n".join(NAMES) + "\n", encoding="utf-8")
        self.run_path = self.base / "run"
        self.draft = self.base / "draft.txt"

    def start(self, day):
        return step(
            "start", "--date", day, "--names", self.names, "--run", self.run_path
        )

    def text(self, title, body):
        self.draft.write_text(f"{title}\n\n{body}\n", encoding="utf-8")
        limits = ("--min-words", WORDS[0], "--max-words", WORDS[1])
        paths = ("--run", self.run_path, "--names", self.names, "--draft", self.draft)
        return step("text", *paths, *limits)

    def speak(self, seconds):
        return tone(self.result(".md").with_suffix(".ogg"), seconds, 1)

    def render(self, scene, template):
        limits = ("--min-seconds", SECONDS[0], "--max-seconds", SECONDS[1])
        paths = ("--run", self.run_path, "--template", template)
        return step("render", *paths, "--scene", scene, *limits)

    def judge(self, name, seconds):
        limits = ("--min-seconds", seconds[0], "--max-seconds", seconds[1])
        return step(name, "--run", self.run_path, "--names", self.names, *limits)

    def check(self, seconds):
        return self.judge("check", seconds)

    def manifest(self, seconds):
        return self.judge("manifest", seconds)

    def result(self, suffix):
        found = list(self.run_path.glob(f"*{suffix}"))
        self.assertEqual(1, len(found), found)
        return found[0]

    def videos(self):
        return list(self.base.rglob("*.mp4"))
