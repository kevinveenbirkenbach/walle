import contextlib
import json
import os
import pty
import shutil
import subprocess
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[3]
CURL = """#!/bin/sh
asked="$(cat)"
case "$asked" in
  *website*) echo '<html>' ;;
  *"/whoami"*"Bearer good-token"*) echo '{"user_id": "@alarm:example.org"}' ;;
  *"/whoami"*) echo '{"errcode": "M_UNKNOWN_TOKEN"}' ;;
  *bot12345:*/getMe*) echo '{"ok": true, "result": {"id": 12345}}' ;;
  *bot67890:*/getMe*) echo '{"ok": true, "result": {"id": 67890}}' ;;
  *bot12345:*/getUpdates*)
    echo '{"ok": true, "result": [{"poll": {}}, {"message": {"chat": {"id": 4242, "type": "private"}}}]}' ;;
  *bot67890:*/getUpdates*) echo '{"ok": true, "result": []}' ;;
  *) echo '{"ok": false}' ;;
esac
"""
VAULT = """#!/bin/sh
for name; do :; done
echo "$name: !vault |"
echo "          $(sha256sum | cut -c1-20)"
"""
PI = """#!/bin/sh
printf '%s\\n' "$*" >>"$HOME/asked"
echo 'pi | CHANGED | rc=0 >>'
echo 'date: 2026-12-21'
echo 'copy: 2026-12-21T09:15'
"""
SERVER = "https://matrix.example.org"
MATRIX = {"BACKUP_NEWS": "matrix", "BACKUP_NEWS_SERVER": SERVER, "BACKUP_NEWS_TO": "!a:example.org"}
TELEGRAM = {"BACKUP_NEWS": "telegram", "BACKUP_NEWS_TO": "42"}
GOOD_BOT, OTHER_BOT, SILENT_BOT = (f"{number}:{'a' * 35}" for number in (12345, 99999, 67890))
KEPT = ("first: 1\nBACKUP_KEY: !vault |\n          abc\n", "last: 2\n")
OLD = 'BACKUP_NEWS_ACCOUNT: "@old:example.org"\nBACKUP_NEWS_TOKEN: !vault |\n          old\n          lines\n'


class AccountTest(unittest.TestCase):
    def setUp(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.place = Path(folder.name)
        (self.place / "host_vars").mkdir()
        self.target = self.place / "host_vars/pi.yml"
        self.target.write_text(OLD.join(KEPT), encoding="utf-8")
        (self.place / "password").write_text("invented", encoding="utf-8")
        self.program("curl", CURL)
        self.program("vault", VAULT)

    def program(self, name, text):
        (self.place / name).write_text(text, encoding="utf-8")
        (self.place / name).chmod(0o700)

    def settings(self, changes):
        lines = (ROOT / "inventory/config.env.example").read_text(encoding="utf-8").splitlines()
        values = dict(line.split("=", 1) for line in lines if line[:1] != "#" and "=" in line)
        found = {name: value.strip('"') if name.startswith("BACKUP_") else "x" for name, value in values.items()}
        found |= {"PI_HOST": "pi", "INSTANCE_HOST": "box", "PI_ADDRESS": "192.0.2.10", "PI_ADMIN_USER": "admin"}
        found |= {"INVENTORY_DIR": str(self.place), "HOME": str(self.place)}
        found |= {"ANSIBLE_VAULT_BIN": str(self.place / "vault"), "VAULT_PASSWORD_FILE": str(self.place / "password")}
        return found | {"PATH": f"{self.place}:{os.environ['PATH']}"} | changes

    def paste(self, token, changes, sure):
        return self.talk(["account.sh"], {b"not see it): ": token, b"you are done. ": "", b"to go on: ": sure}, changes)

    def talk(self, command, answers, changes):
        environment = self.settings(changes)
        child, terminal = pty.fork()
        if child == 0:
            os.execvpe("bash", ["bash", str(ROOT / "scripts/household/backup" / command[0]), *command[1:]], environment)
        shown = b""
        with contextlib.suppress(OSError):
            while piece := os.read(terminal, 4096):
                shown += piece
                for question in [question for question in answers if question in shown]:
                    os.write(terminal, answers.pop(question).encode() + b"\n")
        os.close(terminal)
        return os.waitstatus_to_exitcode(os.waitpid(child, 0)[1]), shown.decode()

    def test_a_working_token_is_kept_locked_and_never_shown(self):
        cases = ((MATRIX, "good-token", "@alarm:example.org"), (TELEGRAM, GOOD_BOT, "12345"))
        for changes, token, account in cases:
            with self.subTest(account):
                status, shown = self.paste(token, changes, "yes")
                self.assertEqual(status, 0, shown)
                text = self.target.read_text(encoding="utf-8")
                self.assertNotIn(token, shown + text)
                self.assertTrue(text.startswith("".join(KEPT) + f'BACKUP_NEWS_ACCOUNT: "{account}"\n'), text)
                self.assertEqual(text.count("BACKUP_NEWS_TOKEN: !vault |\n          "), 1)
                self.assertEqual(len(text.splitlines()), 7)

    def test_a_new_bot_shows_the_number_that_gets_the_messages(self):
        status, shown = self.paste(GOOD_BOT, TELEGRAM | {"BACKUP_NEWS_TO": "none"}, "yes")
        self.assertEqual(status, 0, shown)
        self.assertIn("4242", shown)

    def test_a_linked_inventory_stays_linked(self):
        real = self.place / "real.yml"
        self.target.rename(real)
        self.target.symlink_to(real)
        self.assertEqual(self.paste("good-token", MATRIX, "yes")[0], 0)
        self.assertTrue(self.target.is_symlink())
        self.assertIn("@alarm:example.org", real.read_text(encoding="utf-8"))

    def test_a_wrong_token_and_a_no_change_nothing(self):
        before = self.target.read_text(encoding="utf-8")
        wrong = ((MATRIX, "bad-token"), (MATRIX, 'x"y'), (TELEGRAM, OTHER_BOT), (TELEGRAM, SILENT_BOT), (TELEGRAM, "x"))
        cases = [(*pair, "yes") for pair in wrong] + [(MATRIX, "good-token", "no"), (MATRIX, "good-token", "")]
        for changes, token, sure in cases:
            with self.subTest(token=token, sure=sure):
                self.assertNotEqual(self.paste(token, changes, sure)[0], 0)
                self.assertEqual(self.target.read_text(encoding="utf-8"), before)

    def test_a_key_from_the_paper_counts_only_when_it_was_typed_the_same_twice(self):
        before = "".join(KEPT).replace("BACKUP_KEY", "OTHER")
        key = "-".join(["AB27"] * 8)
        for again, kept in ((key[:-1] + "3", False), (key.lower(), True)):
            with self.subTest(kept=kept):
                self.target.write_text(before, encoding="utf-8")
                status, shown = self.talk(["key.sh"], {b"or Enter: ": key, b"it is right: ": again}, {})
                self.assertEqual(status == 0, kept, shown)
                self.assertEqual(self.target.read_text(encoding="utf-8") != before, kept)

    def test_a_restore_brings_back_the_very_copy_the_plan_showed(self):
        self.program("ssh", "#!/bin/sh\n")
        self.program("ansible", PI)
        paths = {"ANSIBLE_BIN": str(self.place / "ansible"), "INFINITO_DIR": str(self.place)}
        command = ["restore.sh", "2026-12-21"]
        status, shown = self.talk(command, {b"else stops): ": "2026-12-21"}, paths)
        self.assertEqual(status, 0, shown)
        planned, brought = (self.place / "asked").read_text(encoding="utf-8").splitlines()
        self.assertTrue(planned.endswith("plan 2026-12-21"), planned)
        self.assertTrue(brought.endswith("restore 2026-12-21T09:15 2026-12-21"), brought)

    def test_a_setting_that_makes_no_account_is_named(self):
        for changes in (
            {"BACKUP_NEWS": "none"},
            MATRIX | {"BACKUP_NEWS_SERVER": "http://matrix.example.org"},
            MATRIX | {"BACKUP_NEWS_SERVER": "https://website.example.org"},
        ):
            with self.subTest(changes):
                status, shown = self.paste("good-token", changes, "yes")
                self.assertNotEqual(status, 0)
                self.assertIn(next(reversed(changes)) if len(changes) == 1 else "BACKUP_NEWS_SERVER", shown)

    def install(self, changes):
        environment = self.settings(changes | {"ANSIBLE_BIN": str(self.place / "checked")})
        command = ["bash", str(ROOT / "scripts/household/backup/install.sh")]
        done = subprocess.run(command, env=environment, capture_output=True, text=True, check=False)
        self.assertNotEqual(done.returncode, 0)
        return done.stdout + done.stderr

    def test_the_pi_gets_nothing_while_something_is_missing(self):
        self.program("checked-playbook", "#!/bin/sh\n")
        self.target.write_text("".join(KEPT), encoding="utf-8")
        for changes, named in (
            (MATRIX, "BACKUP_NEWS_TOKEN"),
            (TELEGRAM, "BACKUP_NEWS_TOKEN"),
            (MATRIX | {"BACKUP_NEWS_TO": "#room:example.org"}, "BACKUP_NEWS_TO"),
            (MATRIX | {"BACKUP_NEWS_SERVER": "none"}, "BACKUP_NEWS_SERVER"),
            (TELEGRAM | {"BACKUP_NEWS_TO": "none"}, "BACKUP_NEWS_TO"),
        ):
            with self.subTest(changes):
                self.assertIn(named, self.install(changes))
        self.assertNotIn("BACKUP_NEWS", self.install({"BACKUP_NEWS": "none"}))

    def pi_here(self):
        for name in ("ssh", "ssh-keygen"):
            self.program(name, "#!/bin/sh\n")
        walle = {"services": {"hermes": {"matrix": {"user": "@walle:example.org"}}}}
        walle["secrets"] = {"credentials": {"telegram_bot_token": GOOD_BOT}}
        here = {"ansible_connection": "local", "ansible_become": False, "BACKUP_KEY": "x", "BACKUP_NEWS_TOKEN": "x"}
        hosts = {"pi": here, "box": {"applications": {"web-app-hermes": walle}}}
        (self.place / "servers.json").write_text(json.dumps({"all": {"hosts": hosts}}), encoding="utf-8")
        self.program("checked-playbook", '#!/bin/sh\nexec ansible-playbook --check "$@"\n')
        paths = {"INFINITO_DIR": str(self.place), "INVENTORY_FILE": str(self.place / "servers.json")}
        return paths | {"ANSIBLE_LOCALHOST_WARNING": "False"}

    @unittest.skipUnless(shutil.which("ansible-playbook"), "needs ansible-playbook")
    def test_the_system_disk_takes_no_copies(self):
        said = self.install(self.pi_here() | {"BACKUP_NEWS": "none", "BACKUP_DIR": "/usr/walle-copies"})
        self.assertIn("/usr lies on the system disk", said)

    @unittest.skipUnless(shutil.which("ansible-playbook"), "needs ansible-playbook")
    def test_only_a_separate_account_of_the_right_messenger_is_installed(self):
        paths = self.pi_here() | {"BACKUP_DIR": str(self.place / "gone/copies")}
        reached = "gone does not exist on the Pi"
        keys = "BACKUP_KEY: x\nBACKUP_NEWS_TOKEN: x\n"
        for changes, account, allowed in (
            (MATRIX, "@alarm:example.org", True),
            (MATRIX, "@walle:example.org", False),
            (MATRIX, "777", False),
            (TELEGRAM, "777", True),
            (TELEGRAM, "12345", False),
            (TELEGRAM, "@alarm:example.org", False),
        ):
            with self.subTest(changes=changes["BACKUP_NEWS"], account=account):
                self.target.write_text(f'{keys}BACKUP_NEWS_ACCOUNT: "{account}"\n', encoding="utf-8")
                said = self.install(changes | paths)
                self.assertEqual((reached in said, "BACKUP_NEWS_ACCOUNT is" in said), (allowed, not allowed), said)


if __name__ == "__main__":
    unittest.main()
