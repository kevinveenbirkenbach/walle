import json
import re
import shlex
import subprocess

from .. import PROGRAM
from .._machine import FIRST
from .._rig import example
from ._rig import Machine

EAR, JUDGE = "walle-lookout", "walle-judge"
ETC, HOME = "etc/walle-lookout", "var/lib/walle-lookout"
TIMER = "walle-judge.timer"
TOKEN = "the old token\n"
FILES = [f"etc/systemd/system/{name}" for name in ("walle-judge.service", TIMER)]
FILES += [f"{ETC}/lookout.toml", f"{HOME}/.ssh/authorized_keys"]
FILES += ["usr/local/lib/walle-selfcare/walle_selfcare/old"]
SIGN = {"kind": "alive", "boot": FIRST, "step": "cool", "net": "ok"}
MISHAPS = (
    "cp -R |/walle-selfcare.next/",
    "install |walle-judge.timer.next",
    "runuser|",
    "systemctl enable|",
    "mv |.next |/walle-judge.timer",
    "systemctl start |walle-judge.service",
)


class Second(Machine):
    def set_up(self, token):
        """Args:
            token: what the owner pasted; "" keeps the one of the machine.

        Returns:
            The finished setup of the second machine.
        """
        stage = self.root / "stage"
        self.make_stage(stage, "lookout.toml", example("lookout"))
        script = (PROGRAM / "second/install.sh").read_text(encoding="utf-8")
        self.write("stage/install.sh", self.moved(script))
        self.write("stage/sign_key.pub", "ssh-ed25519 sign\n")
        self.write("stage/locked_key.pub", "ssh-ed25519 locked\n")
        if token:
            self.write("stage/token", f"{token}\n")
        return self.start("bash", str(stage / "install.sh"))

    def first_time(self):
        """Returns:
            Nothing; the machine is set up for the first time.
        """
        done = self.set_up("first")
        self.assertEqual(done.returncode, 0, done.stderr)

    def one_account(self):
        """Returns:
            Nothing; the machine looks as when one account did everything.
        """
        self.start("useradd", EAR)
        self.was_there(FILES)
        self.write(f"{ETC}/token", TOKEN)
        self.give(f"{ETC}/token", "root", EAR, 0o640)
        self.give(ETC, "root", EAR, 0o750)
        self.start("systemctl", "enable", "--now", TIMER)

    def readers(self, account, text):
        """Args:
            account: name of a user.
            text: content of a secret.

        Returns:
            Every file with this content he may read.
        """
        found = []
        for top in ("etc", "usr", "var"):
            files = [path for path in (self.root / top).rglob("*") if path.is_file()]
            for path in files:
                same = path.read_bytes() == text.encode()
                if same and self.may(account, path.relative_to(self.root), 4):
                    found.append(path)
        return found


class Accounts(Second):
    def test_only_the_account_that_writes_may_read_the_token(self):
        self.first_time()
        self.assertEqual(self.readers(EAR, "first\n"), [])
        self.assertEqual(len(self.readers(JUDGE, "first\n")), 1)

    def test_each_account_writes_only_its_own_folder(self):
        self.first_time()
        folders = [
            path.relative_to(self.root)
            for path in (self.root / HOME, *(self.root / HOME).rglob("*"))
        ]
        written = {
            account: {str(path) for path in folders if self.may(account, path, 2)}
            for account in (EAR, JUDGE)
        }
        self.assertEqual([len(paths) for paths in written.values()], [1, 1])
        self.assertFalse(written[EAR] & written[JUDGE])

    def test_an_upgrade_takes_the_old_rights_away(self):
        self.one_account()
        self.assertEqual(len(self.readers(EAR, TOKEN)), 1)
        done = self.set_up("")
        self.assertEqual(done.returncode, 0, done.stderr)
        self.assertEqual(self.readers(EAR, TOKEN), [])
        self.assertEqual(len(self.readers(JUDGE, TOKEN)), 1)

    def test_refuses_an_account_with_company(self):
        alone = f"{EAR}:x:900:900::/nowhere:/bin/false\n"
        for passwd, group in (
            (alone, f"{EAR}:x:900:\nextra:x:7:{EAR}\n"),
            (alone, f"{EAR}:x:900:somebody\n"),
            (alone.replace("900:900", "900:4"), f"{EAR}:x:900:\n"),
            (f"{alone}somebody:x:901:900::/:/bin/sh\n", f"{EAR}:x:900:\n"),
            (f"{alone}somebody:x:900:901::/:/bin/sh\n", f"{EAR}:x:900:\n"),
        ):
            with self.subTest(passwd=passwd, group=group):
                self.write("accounts/passwd", f"root:x:0:0::/root:/bin/sh\n{passwd}")
                self.write("accounts/group", f"root:x:0:\nadm:x:4:\n{group}")
                self.assertNotEqual(self.set_up("first").returncode, 0)
                self.assertFalse((self.root / ETC / "token").exists())
                self.assertFalse(self.is_on(TIMER))

    def test_what_the_pi_leaves_reaches_the_judge(self):
        self.first_time()
        keys = self.read(f"{HOME}/.ssh/authorized_keys").splitlines()
        forced = [re.search(r'command="(.*?)"', key).group(1) for key in keys]
        for command, text in zip(forced, (json.dumps(SIGN), ""), strict=True):
            subprocess.run(["sh", "-c", command], input=text, text=True, check=True)
        unit = self.unit("walle-judge.service")
        self.assertEqual(unit["User"], JUDGE)
        words = shlex.split(unit["ExecStart"])
        given = [word for word in words if word.startswith(str(self.root))]
        for path in given:
            self.assertTrue(self.may(JUDGE, path.removeprefix(f"{self.root}/"), 4))
        judged = self.start("env", "-C", unit["WorkingDirectory"], *words)
        self.assertEqual((judged.returncode, judged.stderr), (0, ""))
        files = (self.root / HOME).rglob("*.json")
        self.assertEqual(len([p for p in files if FIRST in p.read_text("utf-8")]), 1)


class Upgrade(Second):
    def test_a_failure_brings_the_old_version_back(self):
        self.one_account()
        for mishap in MISHAPS:
            with self.subTest(mishap):
                self.write("fails", mishap)
                self.assertNotEqual(self.set_up("new").returncode, 0)
                self.write("fails", "")
                self.assertEqual((self.changed(FILES), self.is_on(TIMER)), ([], True))
                self.assertEqual(len(self.readers(EAR, TOKEN)), 1)

    def test_a_first_failure_leaves_no_token_and_no_timer(self):
        self.write("fails", MISHAPS[-1])
        self.assertNotEqual(self.set_up("first").returncode, 0)
        self.assertEqual(self.readers(JUDGE, "first\n"), [])
        self.assertEqual((self.changed([]), self.is_on(TIMER)), ([], False))
