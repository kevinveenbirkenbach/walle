import os
import shutil
import subprocess
from pathlib import Path
from unittest import main

from tests.household.cozmo.privacy import ROOT
from tests.household.cozmo.privacy.home import Home

STUBS = Path(__file__).parent / "stubs"


class TestInstallWithoutTheVoice(Home):
    def setUp(self):
        super().setUp()
        self.box = self.path / "box"
        self.log = self.path / "log"
        self.log.touch()
        self.copy()
        for name in ("useradd", "groupadd", "apt-get", "curl", "docker", "systemd-tmpfiles"):
            self.program(name, f'echo "{name} $*" >> "$LOG"')
        self.program("getent", "exit 1")
        self.program("chown", "exit 0")
        for name in ("id", "install", "systemctl"):
            shutil.copy(STUBS / f"{name}.sh", self.path / "bin" / name)
            (self.path / "bin" / name).chmod(0o755)

    def copy(self):
        for folder in ("scripts/household/voice", "scripts/household/privacy"):
            target = self.path / "source" / folder
            target.parent.mkdir(parents=True, exist_ok=True)
            subprocess.run(["cp", "-r", str(ROOT / folder), str(target)], check=True)
        for script in list((self.path / "source").rglob("*.sh")):
            text = script.read_text()
            for place in ("/usr/local/", "/opt/", "/etc/", "/var/lib/"):
                text = text.replace(place, f"{self.box}{place}")
            script.write_text(text)
        for place in ("usr/local/bin", "opt", "etc/systemd/system", "etc/tmpfiles.d", "var/lib"):
            (self.box / place).mkdir(parents=True)

    def program(self, name, body):
        path = self.path / "bin" / name
        path.write_text(f"#!/usr/bin/env bash\n{body}\n")
        path.chmod(0o755)

    def install(self, voice_is_off):
        places = {**os.environ, "PATH": f"{self.path / 'bin'}{os.pathsep}{os.environ['PATH']}", "LOG": str(self.log), "VOICE": str(voice_is_off)}
        return subprocess.run(["bash", str(self.path / "source/scripts/household/privacy/install.sh")], env=places, capture_output=True, text=True, check=False, timeout=60)

    def test_it_brings_the_guard_and_nothing_of_the_voice(self):
        done = self.install(voice_is_off=1)
        self.assertEqual(done.returncode, 0, done.stderr)
        units = self.box / "etc/systemd/system"
        self.assertTrue((units / "walle-mute.service").exists())
        self.assertTrue((units / "walle-mute.service.d/alone.conf").exists())
        self.assertTrue((self.box / "usr/local/bin/walle-voice").exists())
        self.assertFalse((units / "walle-voice.service").exists())
        self.assertFalse((self.box / "var/lib/walle-voice/models").exists())
        self.assertNotRegex(self.log.read_text(), "apt-get|curl|docker")
        self.assertIn("systemctl restart walle-mute.service", self.log.read_text())

    def test_it_stops_while_the_voice_is_switched_on(self):
        unit = self.box / "etc/systemd/system/walle-voice.service"
        unit.touch()
        self.assertEqual(self.install(voice_is_off=0).returncode, 1)
        self.assertTrue(unit.exists())
        self.assertFalse((self.box / "etc/systemd/system/walle-mute.service.d").exists())

    def test_a_voice_that_is_switched_off_makes_room(self):
        unit = self.box / "etc/systemd/system/walle-voice.service"
        unit.touch()
        done = self.install(voice_is_off=1)
        self.assertEqual(done.returncode, 0, done.stderr)
        self.assertFalse(unit.exists())


if __name__ == "__main__":
    main()
