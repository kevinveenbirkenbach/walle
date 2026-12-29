import json
import os
import shutil
import subprocess
import unittest
from pathlib import Path

from tests.skills.wallet._wallet import OWNER_KEY, PROGRAM, ROOT, Desk, part

problem, settings = part("problem"), part("settings")
COPY = "walle-wallet-practice-bitcoin-words.age"
STUBS = Path(__file__).resolve().parent / "desk"
CHOICES = {
    "WALLET_OWNER_KEY": OWNER_KEY,
    "WALLET_OWNERS": "matrix:@one:example.org telegram:12",
    "WALLET_CHAT": "matrix:!room:example.org",
    "WALLET_TOR": "none",
    "WALLET_BITCOIN_SERVER": "none",
    "WALLET_HANDSHAKE_NODE": "192.0.2.7:12038",
    "WALLET_LIGHTNING_MOST": "0.003",
    "WALLET_BITCOIN_A_DAY": "0.0005",
    "WALLET_HANDSHAKE_A_DAY": "500",
}


class Settings(Desk):
    def written(self, stage, **new):
        """Args:
            stage: practice or real.
            new: settings of config.env that differ.

        Returns:
            The settings of the box as the wallet reads them.
        """
        command = ["python3", "-I", str(PROGRAM / "write_settings.py"), stage, "/srv/walle-shared"]
        done = subprocess.run(command, env=os.environ | CHOICES | new, capture_output=True, text=True, check=True)
        path = self.folder / "box.json"
        path.write_text(done.stdout, encoding="utf-8")
        return settings.load(path)

    def test_practice_stays_on_test_networks(self):
        found = self.written("practice")
        self.assertEqual({"practice"}, {coin.network.stage for coin in found.coins.values()})
        self.assertEqual(("matrix:@one:example.org", "telegram:12"), found.owners)
        self.assertIsNone(found.tor)

    def test_real_money_uses_what_the_owner_names(self):
        found = self.written("real", WALLET_BITCOIN_SERVER="electrum.example.org:50002:s", WALLET_TOR="192.0.2.8:9050")
        self.assertEqual({"real"}, {coin.network.stage for coin in found.coins.values()})
        self.assertEqual("electrum.example.org:50002:s", found.coins["bitcoin"].server)
        self.assertEqual("192.0.2.7:12038", found.coins["handshake"].server)
        self.assertEqual("192.0.2.8:9050", found.tor)
        self.assertNotIn("practice", str(found.state))

    def test_the_owner_and_the_chat_have_to_be_named(self):
        for name in ("WALLET_OWNERS", "WALLET_CHAT"):
            with self.subTest(name=name), self.assertRaises(subprocess.CalledProcessError) as stopped:
                self.written("practice", **{name: "none"})
            self.assertIn(name, stopped.exception.stderr)

    def test_the_secret_part_of_the_key_never_leaves_this_computer(self):
        secret = "AGE-SECRET-KEY-1QQQ"
        with self.assertRaises(subprocess.CalledProcessError) as stopped:
            self.written("practice", WALLET_OWNER_KEY=secret)
        self.assertNotIn(secret, stopped.exception.stdout + stopped.exception.stderr)
        self.assertEqual("none", self.written("practice", WALLET_OWNER_KEY="none").owner_key)

    def test_a_highest_sum_below_the_smallest_channel_is_refused(self):
        with self.assertRaises(problem.Refused):
            self.written("practice", WALLET_LIGHTNING_MOST="0.0019")


class Setup(Desk):
    def setUp(self):
        super().setUp()
        self.box = self.folder / "box"
        (self.box / "shared").mkdir(parents=True)
        (self.box / "shared" / COPY).write_text("sealed", encoding="utf-8")
        self.bin = self.folder / "bin"
        self.bin.mkdir()
        shutil.copy(STUBS / "incus.sh", self.bin / "incus")
        shutil.copy(STUBS / "_ssh.py", self.bin / "ssh")
        for name in ("ansible", "ansible-playbook"):
            shutil.copy(STUBS / "quiet.sh", self.bin / name)
        for program in self.bin.iterdir():
            program.chmod(0o755)

    def make(self, *job, **new):
        """Args:
            job: what setup.sh shall do.
            new: settings of config.env that differ.

        Returns:
            Its exit status and what it says.
        """
        keys = (ROOT / "inventory" / "config.env.example").read_text(encoding="utf-8").splitlines()
        known = {line.partition("=")[0]: str(self.folder) for line in keys if line and not line.startswith("#")}
        around = os.environ | known | CHOICES
        around |= {"PATH": f"{self.bin}:{os.environ['PATH']}", "BOX": str(self.box), "PYTHON_BIN": "python3"}
        around |= {"PI_ADDRESS": "192.0.2.10", "PI_ADMIN_USER": "admin", "DOMAIN_PRIMARY": "example.org", "HERMES_FQDN": "a.example.org"}
        around |= {"INCUS_REMOTE": "walle", "INSTANCE_HOST": "box", "PI_HOST": "pi", "INCUS_PROJECT": "home"}
        around |= {"ANSIBLE_BIN": str(self.bin / "ansible"), "WALLET_COPIES": str(self.folder / "copies")}
        around |= {"INCUS_SOCKET": str(self.folder / "socket"), **new}
        command = ["bash", str(PROGRAM / "setup.sh"), *job]
        done = subprocess.run(command, env=around, capture_output=True, text=True, check=False)
        return done.returncode, done.stdout + done.stderr

    def log(self):
        return (self.box / "log").read_text(encoding="utf-8")

    def stage(self):
        return json.loads((self.box / "settings.json").read_text(encoding="utf-8"))["stage"]

    def test_the_practice_is_set_up_and_the_copies_reach_this_computer(self):
        code, said = self.make("test")
        self.assertEqual(0, code, said)
        self.assertEqual("practice", self.stage())
        log = self.log()
        self.assertLess(log.index("box/install.sh"), log.index("walle-wallet open bitcoin"))
        self.assertIn("walle-wallet open handshake", log)
        self.assertIn("ansible-playbook", log)
        self.assertEqual("sealed", (self.folder / "copies" / COPY).read_text(encoding="utf-8"))
        files = (self.box / "files").read_text(encoding="utf-8").split()
        self.assertIn("box/hsd/signatures.json", files)
        self.assertIn("walle_wallet/safe/keys.py", files)

    def test_no_sealed_copy_is_lost_and_nothing_else_arrives(self):
        self.make("copies")
        (self.box / "shared" / COPY).write_text("something else", encoding="utf-8")
        (self.box / "shared" / ".bashrc").write_text("no", encoding="utf-8")
        (self.box / "shared" / "walle-wallet-link.age").symlink_to(COPY)
        for _ in range(2):
            code, said = self.make("copies")
            self.assertEqual(0, code, said)
        kept = {path.name: path.read_text(encoding="utf-8") for path in (self.folder / "copies").iterdir()}
        self.assertEqual({COPY: "something else", f"{COPY}.~1~": "sealed"}, kept)

    def test_real_money_never_goes_back_to_play_money(self):
        for held in ('{"stage": "real"}', "damaged"):
            (self.box / "settings.json").write_text(held, encoding="utf-8")
            code, said = self.make("test")
            with self.subTest(held=held):
                self.assertEqual(1, code, said)
                self.assertEqual(held, (self.box / "settings.json").read_text(encoding="utf-8"))
        (self.box / "settings.json").write_text('{"stage": "practice"}', encoding="utf-8")
        code, said = self.make("test")
        self.assertEqual(0, code, said)

    def test_real_money_waits_until_the_practice_is_complete(self):
        (self.box / "refuses-ready").touch()
        code, said = self.make("real")
        self.assertEqual(1, code, said)
        self.assertFalse((self.box / "settings.json").exists())
        (self.box / "refuses-ready").unlink()
        code, said = self.make("real")
        self.assertEqual(0, code, said)
        self.assertEqual("real", self.stage())

    def test_a_broken_wallet_with_real_money_is_installed_anew(self):
        (self.box / "refuses-ready").touch()
        (self.box / "settings.json").write_text('{"stage": "real"}', encoding="utf-8")
        code, said = self.make("real")
        self.assertEqual(0, code, said)
        self.assertIn("box/install.sh", self.log())

    def test_the_owner_names_the_address_and_gives_play_coins(self):
        code, said = self.make("opened", "bitcoin", "tb1qfirst")
        self.assertEqual(0, code, said)
        code, said = self.make("gift", "rs1qwalle")
        self.assertEqual(0, code, said)
        log = self.log()
        self.assertIn("walle-wallet opened bitcoin tb1qfirst", log)
        self.assertIn("bank.sh give rs1qwalle", log)

    def test_a_missing_setting_stops_before_anything_happens(self):
        code, said = self.make("test", WALLET_CHAT="")
        self.assertEqual(1, code, said)
        self.assertIn("WALLET_CHAT", said)
        self.assertFalse((self.box / "log").exists())


if __name__ == "__main__":
    unittest.main()
