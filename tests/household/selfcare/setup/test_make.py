import os
import shutil
import subprocess
import tempfile
import unittest
from pathlib import Path

from .. import ROOT

SAY_BACK = Path(__file__).resolve().parent / "say_back.sh"
TAKERS = (
    ("setup-lookout", "LOOKOUT", "scripts/household/selfcare/lookout.sh"),
    ("start-program", "PROGRAM", "scripts/household/selfcare/ask.sh"),
    ("setup-llm-keys", "HUB_ACCOUNTS", "scripts/setup/llm-keys.sh"),
    ("disk-grow", "SIZE", "scripts/pi/run.sh"),
    ("pool-grow", "SIZE", "scripts/pi/run.sh"),
    ("ask", "MESSAGE", "scripts/host/ask.sh"),
    ("ask", "CONVERSATION", "scripts/host/ask.sh"),
)
TRICKS = (
    'a"; touch marker; "',
    "$(shell touch marker)",
    "$$(touch marker)",
    "`touch marker`",
    "plain@host",
)


class Values(unittest.TestCase):
    def setUp(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.folder = Path(folder.name)
        shutil.copy(ROOT / "Makefile", self.folder)
        shutil.copytree(ROOT / "make", self.folder / "make")

    def make(self, script, words, values):
        """Args:
            script: script the target starts; a stand-in keeps what it gets.
            words: arguments of make.
            values: more environment of make.

        Returns:
            The arguments the script got.
        """
        place = self.folder / script
        place.parent.mkdir(parents=True, exist_ok=True)
        shutil.copy(SAY_BACK, place)
        subprocess.run(
            ["make", *words],
            cwd=self.folder,
            env=os.environ | values,
            capture_output=True,
            check=True,
        )
        return (self.folder / "said").read_text(encoding="utf-8").splitlines()

    def test_a_value_stays_plain_text(self):
        for target, name, script in TAKERS:
            for value in TRICKS:
                for words, values in (
                    ([target, f"{name}={value}"], {}),
                    ([target, "-e"], {name: value}),
                ):
                    with self.subTest(target=target, value=value, words=words):
                        self.assertIn(value, self.make(script, words, values))
                        self.assertFalse((self.folder / "marker").exists())


if __name__ == "__main__":
    unittest.main()
