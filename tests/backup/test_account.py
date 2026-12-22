import os
import pty
import subprocess
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
CURL = """#!/bin/sh
asked="$(cat)"
case "$asked" in
  *"/whoami"*"Bearer good-token"*) echo '{"user_id": "@alarm:example.org"}' ;;
  *"/whoami"*) echo '{"errcode": "M_UNKNOWN_TOKEN"}' ;;
  *bot12345:*/getMe*) echo '{"ok": true, "result": {"id": 12345}}' ;;
  *) echo '{"ok": false}' ;;
esac
"""
VAULT = """#!/bin/sh
echo "BACKUP_NEWS_TOKEN: !vault |"
echo "          $(sha256sum | cut -c1-20)"
"""
SERVER = "https://matrix.example.org"
MATRIX = {"BACKUP_NEWS": "matrix", "BACKUP_NEWS_SERVER": SERVER, "BACKUP_NEWS_TO": "!a:example.org"}
TELEGRAM = {"BACKUP_NEWS": "telegram", "BACKUP_NEWS_TO": "-42"}
GOOD_BOT, OTHER_BOT = f"12345:{'a' * 35}", f"99999:{'a' * 35}"


class AccountTest(unittest.TestCase):
    def setUp(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.place = Path(folder.name)
        (self.place / "host_vars").mkdir()
        self.target = self.place / "host_vars/pi.yml"
        self.target.write_text("first: 1\nBACKUP_KEY: !vault |\n          abc\nlast: 2\n", encoding="utf-8")
        for name, text in (("curl", CURL), ("vault", VAULT), ("password", "invented")):
            (self.place / name).write_text(text, encoding="utf-8")
            (self.place / name).chmod(0o700)

    def settings(self, changes):
        lines = (ROOT / "inventory/config.env.example").read_text(encoding="utf-8").splitlines()
        values = dict(line.split("=", 1) for line in lines if line[:1] != "#" and "=" in line)
        found = {name: value.strip('"') if name.startswith("BACKUP_") else "x" for name, value in values.items()}
        found |= {"PI_HOST": "pi", "PI_ADDRESS": "192.0.2.10", "PI_ADMIN_USER": "admin"}
        found |= {"INVENTORY_DIR": str(self.place), "HOME": str(self.place)}
        found |= {"ANSIBLE_VAULT_BIN": str(self.place / "vault"), "VAULT_PASSWORD_FILE": str(self.place / "password")}
        return found | {"PATH": f"{self.place}:{os.environ['PATH']}"} | changes

    def paste(self, token, changes):
        environment = self.settings(changes)
        child, terminal = pty.fork()
        if child == 0:
            os.execvpe("bash", ["bash", str(ROOT / "scripts/backup/account.sh")], environment)
        shown = b""
        try:
            while piece := os.read(terminal, 4096):
                if b"not see it): " in piece:
                    os.write(terminal, token.encode() + b"\n")
                shown += piece
        except OSError:
            pass
        os.close(terminal)
        return os.waitstatus_to_exitcode(os.waitpid(child, 0)[1]), shown.decode()

    def test_a_working_token_is_kept_locked_and_never_shown(self):
        cases = ((MATRIX, "good-token", "@alarm:example.org"), (TELEGRAM, GOOD_BOT, "12345"))
        for changes, token, account in cases:
            with self.subTest(account):
                status, shown = self.paste(token, changes)
                self.assertEqual(status, 0, shown)
                text = self.target.read_text(encoding="utf-8")
                self.assertNotIn(token, shown + text)
                self.assertEqual(text.count("BACKUP_NEWS_TOKEN: !vault |\n          "), 1)
                self.assertIn(f'BACKUP_NEWS_ACCOUNT: "{account}"\n', text)
                self.assertTrue(text.startswith("first: 1\nBACKUP_KEY: !vault |\n          abc\nlast: 2\n"))
                self.assertEqual(text.count("BACKUP_NEWS_ACCOUNT"), 1)

    def test_a_wrong_token_changes_nothing(self):
        before = self.target.read_text(encoding="utf-8")
        cases = ((MATRIX, "bad-token"), (MATRIX, 'x"y'), (TELEGRAM, OTHER_BOT), (TELEGRAM, "good-token"))
        for changes, token in cases:
            with self.subTest(token):
                self.assertNotEqual(self.paste(token, changes)[0], 0)
                self.assertEqual(self.target.read_text(encoding="utf-8"), before)

    def test_a_place_that_cannot_get_a_message_is_named(self):
        for changes in (
            {"BACKUP_NEWS": "none"},
            MATRIX | {"BACKUP_NEWS_SERVER": "http://matrix.example.org"},
            MATRIX | {"BACKUP_NEWS_TO": "#room:example.org"},
            TELEGRAM | {"BACKUP_NEWS_TO": "none"},
        ):
            with self.subTest(changes):
                status, shown = self.paste("good-token", changes)
                self.assertNotEqual(status, 0)
                self.assertIn("FAIL: BACKUP_NEWS", shown)

    def test_the_pi_gets_nothing_while_the_token_is_missing(self):
        (self.place / "ansible-playbook").write_text("#!/bin/sh\n", encoding="utf-8")
        (self.place / "ansible-playbook").chmod(0o700)
        command = ["bash", str(ROOT / "scripts/backup/install.sh")]
        for changes, named in ((MATRIX, True), (TELEGRAM, True), ({"BACKUP_NEWS": "none"}, False)):
            with self.subTest(changes):
                environment = self.settings(changes | {"ANSIBLE_BIN": str(self.place / "ansible")})
                done = subprocess.run(command, env=environment, capture_output=True, text=True, check=False)
                self.assertNotEqual(done.returncode, 0)
                self.assertEqual("BACKUP_NEWS_TOKEN" in done.stderr, named, done.stderr)


if __name__ == "__main__":
    unittest.main()
