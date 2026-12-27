import json
import os
import shutil
import subprocess
import unittest
from pathlib import Path

from tests.skills.wallet._wallet import PROGRAM, Desk

STUBS = Path(__file__).resolve().parent / "desk"


class Programs(Desk):
    def setUp(self):
        super().setUp()
        self.bin = self.folder / "bin"
        self.bin.mkdir()

    def stand_in(self, script, *names):
        """Args:
            script: a file of the folder desk.
            names: the programs in whose place it runs.
        """
        for name in names:
            shutil.copy(STUBS / script, self.bin / name)
            (self.bin / name).chmod(0o755)

    def run_script(self, script, **around):
        path = f"{self.bin}:{os.environ['PATH']}"
        return subprocess.run(["bash", str(script)], env={"PATH": path, "BOX": str(self.folder), **around}, capture_output=True, text=True)

    def log(self):
        path = self.folder / "log"
        return path.read_text(encoding="utf-8") if path.exists() else ""


class Way(Programs):
    def test_the_box_hears_of_the_vpn_only_while_the_tunnel_stands(self):
        self.stand_in("quiet.sh", "incus")
        self.stand_in("wg.sh", "wg")
        for age, heard in ((60, True), (600, False), (None, False)):
            (self.folder / "log").unlink(missing_ok=True)
            around = {} if age is None else {"AGE": str(age)}
            done = self.run_script(PROGRAM / "pi" / "way.sh", PROJECT="home", **around)
            with self.subTest(age=age):
                self.assertEqual(0, done.returncode, done.stderr)
                self.assertEqual(heard, "touch /run/walle-vpn" in self.log())


class Box(Programs):
    def setUp(self):
        super().setUp()
        self.source, self.root = self.folder / "source", self.folder / "root"
        shutil.copytree(PROGRAM, self.source)
        for place in ("opt", "etc", "units", "bin"):
            (self.root / place).mkdir(parents=True)
        script = self.source / "box" / "install.sh"
        text = script.read_text(encoding="utf-8")
        for old, new in (("/opt/", "opt/"), ("/etc/systemd/system", "units"), ("/etc/walle", "etc/walle"), ("/usr/local/bin/", "bin/")):
            text = text.replace(f"={old}", f"={self.root}/{new}")
        script.write_text(text, encoding="utf-8")
        start = self.source / "box" / "start.py"
        start.write_text(f"import sys\n\nsys.modules['qrcode'] = sys\n{start.read_text(encoding='utf-8')}", encoding="utf-8")
        shutil.copy(STUBS / "quiet.sh", self.source / "box" / "programs.sh")
        self.stand_in("id.sh", "id")
        self.stand_in("quiet.sh", "getent", "systemctl")

    def install(self, **new):
        """Args:
            new: settings that differ from those of the practice.

        Returns:
            The exit status and what install.sh says.
        """
        around = {"PATH": f"{self.bin}:{os.environ['PATH']}", "BOX": str(self.folder)}
        command = ["bash", str(self.source / "box" / "install.sh")]
        done = subprocess.run(command, input=json.dumps(self.fields(**new)), env=around, capture_output=True, text=True)
        return done.returncode, done.stdout + done.stderr

    def held(self):
        return {str(path.relative_to(self.root)): path.read_bytes() for path in self.root.rglob("*") if path.is_file() and ".new" not in str(path)}

    def test_settings_that_do_not_fit_leave_the_old_wallet_in_place(self):
        code, said = self.install()
        self.assertEqual(0, code, said)
        before = self.held()
        self.assertIn("etc/walle-wallet/settings.json", before)
        (self.source / "walle_wallet" / "newer.py").touch()
        code, said = self.install(lightning_most="none")
        self.assertEqual(1, code, said)
        self.assertEqual(before, self.held())
        code, said = self.install(lightning_most="0.02")
        self.assertEqual(0, code, said)
        self.assertIn("opt/walle-wallet/program/walle_wallet/newer.py", self.held())


class Install(Programs):
    def setUp(self):
        super().setUp()
        self.box = self.folder / "source"
        shutil.copytree(PROGRAM / "box", self.box)
        script = self.box / "programs.sh"
        script.write_text(script.read_text(encoding="utf-8").replace("/opt/walle-wallet", str(self.folder / "opt")), encoding="utf-8")
        self.stand_in("id.sh", "id")
        self.stand_in("dpkg.sh", "dpkg-query")
        self.stand_in("quiet.sh", "node", "npm", "apt-get", "apt-mark")

    def test_a_part_of_hsd_without_a_good_signature_is_never_installed(self):
        path = self.box / "hsd" / "signatures.json"
        found = json.loads(path.read_text(encoding="utf-8"))
        found["packages"][0]["sig"], found["packages"][1]["sig"] = found["packages"][1]["sig"], found["packages"][0]["sig"]
        path.write_text(json.dumps(found), encoding="utf-8")
        done = self.run_script(self.box / "programs.sh")
        self.assertEqual(1, done.returncode, done.stderr)
        self.assertIn("no good signature", done.stderr)
        self.assertNotIn("npm ci", self.log())
        self.assertFalse((self.folder / "opt").exists())

    def test_hsd_with_good_signatures_is_built_once(self):
        for _ in range(2):
            done = self.run_script(self.box / "programs.sh")
            self.assertEqual(0, done.returncode, done.stderr)
        self.assertEqual(1, self.log().count("npm ci"))
        self.assertTrue((self.folder / "opt" / "hsd" / "package-lock.json").exists())


if __name__ == "__main__":
    unittest.main()
