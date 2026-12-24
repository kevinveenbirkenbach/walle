import os
import shutil
import subprocess
import tempfile
import unittest
from pathlib import Path

SCRIPT = Path(__file__).resolve().parents[3] / "scripts" / "agent" / "cozmo" / "box" / "seal.sh"
STUBS = Path(__file__).parent / "stubs"
SECRET = "0" * 6 + "1" * 6


class TestSeal(unittest.TestCase):
    def setUp(self) -> None:
        self.folder = Path(self.enterContext(tempfile.TemporaryDirectory()))
        self.unit = self.folder / "walle-cozmo-wifi.service.d"
        shutil.copy(STUBS / "systemd-creds.sh", self.folder / "systemd-creds")
        (self.folder / "systemd-creds").chmod(0o755)

    def seal(self, secret: str, **more: str) -> int:
        environment = {"PATH": f"{self.folder}:{os.environ['PATH']}", **more}
        command = ["bash", SCRIPT, self.unit, "wifi-key"]
        return subprocess.run(command, input=secret, env=environment, capture_output=True, text=True).returncode

    def test_the_secret_stands_locked_in_a_file_only_root_reads(self) -> None:
        self.assertEqual(self.seal(SECRET), 0)
        sealed = self.unit / "wifi-key.conf"
        self.assertEqual(sealed.read_text(), f"[Service]\nSetCredentialEncrypted=wifi-key: \\\n        {SECRET[::-1]}\n")
        self.assertEqual(sealed.stat().st_mode & 0o777, 0o600)
        self.assertEqual([path.name for path in self.unit.iterdir()], ["wifi-key.conf"])

    def test_a_failure_keeps_the_file_of_before(self) -> None:
        self.assertEqual(self.seal(SECRET), 0)
        before = (self.unit / "wifi-key.conf").read_text()
        self.assertNotEqual(self.seal("another one", BROKEN="1"), 0)
        self.assertEqual((self.unit / "wifi-key.conf").read_text(), before)


if __name__ == "__main__":
    unittest.main()
