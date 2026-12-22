import contextlib
import io
import shutil
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
SKILL = ROOT / "inner" / "skills" / "walle-nightly-media"
TEMPLATE = SKILL / "templates" / "living-room.svg"
sys.path.insert(0, str(SKILL / "scripts"))

import nightly

DAY = "2020-02-29"
NAMES = ("Quillon", "Zéphyra Wrenfield", "Tamsin")
WORDS = ("10", "40")
SECONDS = ("2", "4")
TITLE = "The Patient Lamp"
BODY = "The lamp waited in the quiet room and it did not mind the dark at all."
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


def tone(path, seconds, *encoding):
    """Args:
        path: path of the new sound file.
        seconds: its length.
        encoding: ffmpeg options for its format.
    """
    source = f"sine=frequency=220:duration={seconds}"
    command = ["ffmpeg", "-v", "error", "-y", "-f", "lavfi", "-i", source]
    subprocess.run([*command, *encoding, str(path)], check=True)


class NightCase(unittest.TestCase):
    def setUp(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.base = Path(folder.name)
        self.names = self.base / "names.txt"
        self.names.write_text("\n".join(NAMES) + "\n", encoding="utf-8")
        self.run_path = self.base / "run"
        self.draft = self.base / "draft.txt"

    def start(self, day=DAY):
        return step(
            "start", "--date", day, "--names", self.names, "--run", self.run_path
        )

    def text(self, title=TITLE, body=BODY, words=WORDS):
        self.draft.write_text(f"{title}\n\n{body}\n", encoding="utf-8")
        limits = ("--min-words", words[0], "--max-words", words[1])
        paths = ("--run", self.run_path, "--names", self.names, "--draft", self.draft)
        return step("text", *paths, *limits)

    def speak(self, seconds=3, channels="1", suffix=".ogg"):
        sound = self.result(".md").with_suffix(suffix)
        options = ("-ac", channels, "-ar", "48000", "-c:a", "libopus")
        tone(sound, seconds, *options, "-f", "ogg")
        return sound

    def render(self, scene="sofa", template=TEMPLATE, seconds=SECONDS):
        limits = ("--min-seconds", seconds[0], "--max-seconds", seconds[1])
        paths = ("--run", self.run_path, "--template", template)
        return step("render", *paths, "--scene", scene, *limits)

    def check(self, seconds=SECONDS):
        limits = ("--min-seconds", seconds[0], "--max-seconds", seconds[1])
        return step("check", "--run", self.run_path, *limits)

    def result(self, suffix):
        found = list(self.run_path.glob(f"*{suffix}"))
        self.assertEqual(1, len(found), found)
        return found[0]

    def videos(self):
        return list(self.base.rglob("*.mp4"))
