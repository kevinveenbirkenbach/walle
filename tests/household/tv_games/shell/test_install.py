from __future__ import annotations

import csv
import hashlib
import os
import shutil
import subprocess
import tempfile
import unittest
from pathlib import Path

from tests.household.tv_games.box import BOX

FAKE = Path(__file__).with_name("fake_system.sh")
COMMANDS = ("id", "dpkg", "dpkg-query", "apt-get", "apt-cache", "curl", "useradd", "usermod", "getent", "runuser", "install", "chown", "systemctl")
MENU = "#!/bin/sh\nmkdir squashfs-root\nprintf menu >squashfs-root/AppRun\nchmod 755 squashfs-root/AppRun\n"
SYSTEM = ("/dev/input/", "/etc/", "/opt/", "/usr/local/", "/var/lib/")


class InstallTest(unittest.TestCase):
    def setUp(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.root = Path(folder.name)
        self.skill = self.root / "skill"
        self.system = self.root / "system"
        self.state = self.root / "state"
        self.state.mkdir()
        shutil.copytree(BOX.parent, self.skill)
        script = self.skill / "install.sh"
        text = script.read_text(encoding="utf-8")
        for path in SYSTEM:
            text = text.replace(path, f"{self.system}{path}")
        script.write_text(text, encoding="utf-8")
        for path in ("etc/apt/sources.list.d", "opt", "usr/local/lib", "var/lib", "srv/games"):
            (self.system / path).mkdir(parents=True)
        (self.system / "etc/os-release").write_text("VERSION_CODENAME=trixie\n", encoding="utf-8")
        self.fill_state()
        self.settings = self.root / "games.env"
        self.values = {
            "GAMES_ROMS_DIR": f"{self.system}/srv/games/roms",
            "GAMES_SAVES_DIR": f"{self.system}/srv/games/saves",
            "GAMES_PICTURES_DIR": f"{self.system}/srv/games/pictures",
            "GAMES_NON_FREE": "no",
            "GAMES_OLLAMA_CONTAINER": "none",
            "GAMES_SOUND_DEVICE": "default:CARD=vc4hdmi0",
        }

    def fill_state(self):
        links = self.root / "bin"
        links.mkdir()
        for name in COMMANDS:
            shutil.copyfile(FAKE, links / name)
            (links / name).chmod(0o755)
        for name in ("packages", "groups", "locked"):
            (self.state / name).touch()
        (self.state / "download").write_text(MENU, encoding="utf-8")
        self.pins = self.skill / "box/downloads.tsv"
        rows = self.pin_rows()
        rows[0][2] = hashlib.sha256(MENU.encode()).hexdigest()
        self.write_pins(rows)
        self.offer(rows)

    def pin_rows(self):
        with self.pins.open(encoding="utf-8", newline="") as pins:
            return list(csv.reader(pins, delimiter="\t"))

    def write_pins(self, rows):
        self.pins.write_text("".join("\t".join(row) + "\n" for row in rows), encoding="utf-8")

    def offer(self, rows):
        offers = "".join(f"Package: {name}\nVersion: {version}\nSHA256: {checksum}\n\n" for name, version, checksum, _source in rows)
        (self.state / "offers").write_text(offers, encoding="utf-8")

    def install(self):
        example = (self.skill / "box/games.env.example").read_text(encoding="utf-8")
        self.settings.write_text(example + "".join(f"{key}={value}\n" for key, value in self.values.items()), encoding="utf-8")
        environment = {"PATH": f"{self.root / 'bin'}:/usr/bin:/bin", "FAKE_STATE": str(self.state)}
        done = subprocess.run(["bash", str(self.skill / "install.sh"), str(self.settings)], env=environment, capture_output=True, text=True, check=False)
        self.assertNotIn("the stand-in does not know", done.stderr)
        return done

    def files(self):
        return {str(path): (path.lstat().st_mtime_ns, path.lstat().st_mode) for path in self.system.rglob("*")}

    def calls(self, command):
        return [line for line in (self.state / "calls").read_text(encoding="utf-8").splitlines() if line.startswith(command)]

    def test_the_second_run_changes_nothing(self):
        first = self.install()
        self.assertEqual(first.returncode, 0, first.stderr)
        self.assertTrue(os.access(self.system / "opt/walle-tv-games/es-de/AppRun", os.X_OK))
        self.assertTrue((self.system / "srv/games/saves/gbc").is_dir())
        before = self.files()
        second = self.install()
        self.assertEqual((second.returncode, second.stderr), (0, ""))
        self.assertIn(" 0 change(s)", second.stdout)
        self.assertEqual(self.files(), before)
        self.assertEqual(len(self.calls("apt-get install")), 1)

    def test_a_download_that_is_not_the_pinned_one_is_named_and_leaves_nothing(self):
        (self.state / "download").write_text(MENU + "touch /tmp/other\n", encoding="utf-8")
        done = self.install()
        self.assertEqual(done.returncode, 1)
        self.assertIn(self.pin_rows()[0][3], done.stderr)
        self.assertEqual(list((self.system / "opt/walle-tv-games").iterdir()), [])
        self.assertEqual(self.calls("apt-get install"), [])

    def test_a_package_other_than_the_tested_one_is_named_and_not_installed(self):
        rows = self.pin_rows()
        cases = {"other version": [[row[0], "9.9", *row[2:]] if row[0] == "cage" else row for row in rows], "other content": [[*row[:2], "0" * 64, row[3]] if row[0] == "cage" else row for row in rows]}
        for name, offered in cases.items():
            self.offer(offered)
            done = self.install()
            with self.subTest(name=name):
                self.assertEqual(done.returncode, 1)
                self.assertIn("cage", done.stderr)
                self.assertEqual(self.calls("apt-get install"), [])

    def test_a_package_without_a_pin_is_named_and_not_installed(self):
        self.write_pins([row for row in self.pin_rows() if row[0] != "procps"])
        done = self.install()
        self.assertEqual((done.returncode, self.calls("apt-get install")), (1, []))
        self.assertIn("procps", done.stderr)

    def test_a_missing_setting_is_named_and_nothing_is_written(self):
        before = self.files()
        for key in self.values:
            with self.subTest(key=key):
                kept, self.values[key] = self.values[key], ""
                done = self.install()
                self.values[key] = kept
                self.assertEqual(done.returncode, 1)
                self.assertIn(key, done.stderr)
        self.assertEqual(self.files(), before)

    def test_a_disk_that_is_not_plugged_in_is_named(self):
        self.values["GAMES_ROMS_DIR"] = f"{self.system}/srv/gone/roms"
        before = self.files()
        done = self.install()
        self.assertEqual((done.returncode, self.files()), (1, before))
        self.assertIn(f"{self.system}/srv/gone", done.stderr)

    @unittest.skipIf(os.geteuid() == 0, "root can write everywhere")
    def test_games_on_a_disk_the_box_can_only_read(self):
        games = self.system / "srv/games/roms"
        games.mkdir()
        games.chmod(0o555)
        done = self.install()
        self.assertEqual((done.returncode, list(games.iterdir())), (0, []), done.stderr)
        self.assertTrue((self.system / "srv/games/saves/gbc").is_dir())

    def test_a_save_folder_of_somebody_else_is_named(self):
        locked = f"{self.system}/srv/games/saves/gbc"
        (self.state / "locked").write_text(f"{locked}\n", encoding="utf-8")
        done = self.install()
        self.assertEqual(done.returncode, 1)
        self.assertIn(locked, done.stderr)


if __name__ == "__main__":
    unittest.main()
