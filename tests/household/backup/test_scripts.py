import contextlib
import datetime
import hashlib
import json
import os
import sqlite3
import subprocess
import tempfile
import time
import unittest.mock
import zipfile
from pathlib import Path

from scripts.household.backup.pi.in_box import inside
from scripts.household.backup.pi.walle_backup import run, trial, withdrawn

ROOT = Path(__file__).resolve().parents[3]
SERVER = ROOT / "scripts/household/backup/second"
STUB = '#!/bin/sh\necho "$@" > "$HOME/asked"\n'


class ServerTest(unittest.TestCase):
    def setUp(self):
        home = tempfile.TemporaryDirectory()
        self.addCleanup(home.cleanup)
        self.home = Path(home.name)
        self.store = self.home / "walle-copies"
        (self.home / "bin").mkdir()
        self.program("rclone", STUB)
        self.program("df", '#!/bin/sh\ncat "$HOME/used"\n')
        self.fill(40, 3)
        self.now = datetime.date.today().strftime("%Y-%m")

    def program(self, name, text):
        (self.home / "bin" / name).write_text(text, encoding="utf-8")
        (self.home / "bin" / name).chmod(0o755)

    def fill(self, space, files):
        (self.home / "new").write_text(f"Use% IUse%\n {space}%  {files}%\n", encoding="utf-8")
        (self.home / "new").rename(self.home / "used")

    def month(self, name, copies):
        for part in ("data/ab", "index", "keys", "snapshots"):
            (self.store / name / part).mkdir(parents=True)
        (self.store / name / "config").write_text("x", encoding="utf-8")
        for number in range(copies):
            content = f"{name} {number}".encode()
            (self.store / name / "snapshots" / hashlib.sha256(content).hexdigest()).write_bytes(content)

    def run_script(self, script, *args, asked=None):
        environment = {"HOME": str(self.home), "PATH": f"{self.home / 'bin'}:{os.environ['PATH']}"}
        if asked is not None:
            environment["SSH_ORIGINAL_COMMAND"] = asked
        command = ["bash", str(SERVER / script), *args]
        return subprocess.run(command, env=environment, capture_output=True, text=True, check=False)

    def test_the_pi_opens_the_month_only_for_adding(self):
        done = self.run_script("serve.sh", asked=f"month {self.now} serve restic --stdio --b2-hard-delete /")
        self.assertEqual(done.returncode, 0)
        words = (self.home / "asked").read_text(encoding="utf-8").split()
        self.assertIn("--append-only", words)
        self.assertEqual(words[-1], str(self.store / self.now))
        self.assertNotIn("/", words)

    def test_the_pi_gets_nothing_else(self):
        asked = (
            "",
            "rm -rf walle-copies",
            "month ../x",
            "month 2099-01",
            "check",
            "months;id",
            f"month {self.now}/..",
            "sh",
        )
        for words in asked:
            with self.subTest(words):
                if words != "months;id":
                    self.assertNotEqual(self.run_script("serve.sh", asked=words).returncode, 0)
                else:
                    self.assertNotIn("uid=", self.run_script("serve.sh", asked=words).stdout)
                self.assertFalse((self.home / "asked").exists())

    def writable(self, month):
        paths = [self.store / month, *(self.store / month).rglob("*")]
        return {path.relative_to(self.store / month).parts[:1] for path in paths if path.stat().st_mode & 0o222}

    def test_a_month_that_is_over_and_the_keys_of_the_running_one_are_closed(self):
        for month in ("2026-01", self.now):
            self.month(month, copies=1)
            self.assertEqual(self.run_script("serve.sh", asked=f"month {month}").returncode, 0)
        self.assertEqual(self.writable("2026-01"), set())
        self.assertFalse((self.store / self.now / "keys").stat().st_mode & 0o222)
        self.assertIn(("snapshots",), self.writable(self.now))
        for number in range(2, 9):
            self.month(f"2026-{number:02d}", copies=1)
        self.assertEqual(self.run_script("tidy.sh", "7").returncode, 0)
        self.assertFalse((self.store / "2026-01").exists())

    def test_a_clock_that_was_ahead_for_a_moment_locks_the_running_month_only_until_the_next_run(self):
        self.month(self.now, copies=1)
        for folder in (self.store / self.now).rglob("*"):
            folder.chmod(folder.stat().st_mode & ~0o222)
        self.assertEqual(self.run_script("serve.sh", asked=f"month {self.now}").returncode, 0)
        self.assertLessEqual({("data",), ("snapshots",)}, self.writable(self.now))
        self.assertFalse((self.store / self.now / "keys").stat().st_mode & 0o222)

    def test_a_full_disk_takes_nothing_new_and_still_gives_the_copies_back(self):
        self.month(self.now, copies=1)
        for space, files in ((95, 3), (40, 99)):
            with self.subTest(space=space, files=files):
                self.fill(space, files)
                self.assertEqual(self.run_script("serve.sh", asked=f"month {self.now}").returncode, 0)
                self.assertEqual(self.writable(self.now), set())
                self.assertNotEqual(self.run_script("serve.sh", asked="room").returncode, 0)
                self.fill(40, 3)
                self.assertEqual(self.run_script("serve.sh", asked="room").returncode, 0)
                self.assertEqual(self.run_script("serve.sh", asked=f"month {self.now}").returncode, 0)
                self.assertLessEqual({("data",), ("snapshots",)}, self.writable(self.now))

    def test_a_disk_nobody_can_measure_takes_nothing_new(self):
        self.month(self.now, copies=1)
        self.program("df", "#!/bin/sh\nexit 1\n")
        self.assertNotEqual(self.run_script("serve.sh", asked="room").returncode, 0)
        self.assertEqual(self.run_script("serve.sh", asked=f"month {self.now}").returncode, 0)
        self.assertEqual(self.writable(self.now), set())

    def test_a_disk_that_fills_up_ends_the_connection(self):
        self.program("rclone", '#!/bin/sh\ntouch "$HOME/asked"\nexec /bin/sleep 20\n')
        self.program("sleep", "#!/bin/sh\nexec /bin/sleep 0.1\n")
        environment = {"HOME": str(self.home), "PATH": f"{self.home / 'bin'}:{os.environ['PATH']}"}
        environment["SSH_ORIGINAL_COMMAND"] = f"month {self.now}"
        with subprocess.Popen(["bash", str(SERVER / "serve.sh")], env=environment) as served:
            time.sleep(1)
            self.assertTrue((self.home / "asked").exists())
            self.assertIsNone(served.poll())
            self.fill(96, 3)
            self.assertNotEqual(served.wait(timeout=10), 0)

    def test_a_month_that_never_got_its_config_starts_over_only_while_it_is_empty(self):
        self.month(self.now, copies=0)
        (self.store / self.now / "config").unlink()
        key = self.store / self.now / "keys/half"
        key.touch()
        self.assertEqual(self.run_script("serve.sh", asked=f"month {self.now}").returncode, 0)
        self.assertFalse(key.exists())
        for part in ("data/ab", "snapshots"):
            with self.subTest(part):
                kept = self.store / self.now / part / "piece"
                kept.parent.mkdir(parents=True)
                kept.touch()
                self.assertNotEqual(self.run_script("serve.sh", asked=f"month {self.now}").returncode, 0)
                self.assertTrue(kept.exists())
                kept.unlink()

    def test_the_server_finds_a_changed_byte(self):
        self.month(self.now, copies=2)
        self.assertEqual(self.run_script("serve.sh", asked=f"check {self.now}").stdout, "")
        broken = sorted((self.store / self.now / "snapshots").iterdir())[0]
        broken.write_bytes(b"other")
        done = self.run_script("serve.sh", asked=f"check {self.now}")
        self.assertEqual(done.stdout.split(), [f"snapshots/{broken.name}"])

    def test_old_months_go_and_empty_ones_do_not_count(self):
        for number in range(1, 10):
            self.month(f"2026-{number:02d}", copies=1)
        self.month("2026-10", copies=0)
        self.assertEqual(self.run_script("tidy.sh", "7").returncode, 0)
        left = sorted(path.name for path in self.store.iterdir())
        self.assertEqual(left, [f"2026-{number:02d}" for number in range(3, 11)])

    def test_a_small_or_missing_number_deletes_nothing(self):
        for number in range(1, 10):
            self.month(f"2026-{number:02d}", copies=1)
        for args in ((), ("0",), ("6",), ("-7",), ("x",)):
            with self.subTest(args):
                self.assertNotEqual(self.run_script("tidy.sh", *args).returncode, 0)
                self.assertEqual(len(list(self.store.iterdir())), 9)

    @unittest.skipIf(os.getuid() == 0, "as root it would write units into this machine")
    def test_only_a_user_made_for_the_copies_gets_a_lost_folder_back(self):
        self.program("id", "#!/bin/sh\necho 0\n")
        self.program("getent", '#!/bin/sh\necho "copies:x:1:1::$HOME:/bin/sh"\n')
        self.program("install", '#!/bin/sh\nfor last; do :; done\nmkdir -p "$last"\n')
        for name in ("chown", "systemctl"):
            self.program(name, "#!/bin/sh\n")
        keys = self.home / ".ssh/authorized_keys"
        keys.parent.mkdir()
        for line, made in (("ssh-ed25519 AAAA somebody", False), ('command="/usr/local/lib/walle-copies/serve.sh" x', True)):
            with self.subTest(made=made):
                keys.write_text(f"{line}\n", encoding="utf-8")
                done = self.run_script("setup.sh", "copies", "ssh-ed25519 AAAA walle-backup")
                self.assertEqual((self.store.is_dir(), "exists already" in done.stderr), (made, not made), done.stderr)


class Here:
    def run(self, *words, timeout, stdin):
        return run.call(words, stdin=stdin, timeout=timeout)


class BuildTest(unittest.TestCase):
    def test_the_program_for_the_pi_brings_a_deletion_that_works_in_another_box(self):
        with tempfile.TemporaryDirectory() as folder:
            place, consent = Path(folder), "20260814T193207Z"
            built = place / "walle-backup.pyz"
            subprocess.run(["bash", str(ROOT / "scripts/household/backup/build.sh"), str(built)], check=True)
            with zipfile.ZipFile(built) as packed:
                program = packed.read("walle_backup/forget.pyz")
            (place / "data/people" / consent).mkdir(parents=True)
            settings = unittest.mock.Mock(agent_data=str(place / "data"), folder=folder)
            with (
                unittest.mock.patch.object(withdrawn, "PROGRAM", str(place / "sent.pyz")),
                unittest.mock.patch.object(withdrawn, "KEPT", place / "kept.csv"),
                unittest.mock.patch.object(withdrawn.pkgutil, "get_data", return_value=program),
            ):
                said = withdrawn.apply(settings, Here(), {consent: "2026-10-01"})
                self.assertEqual(said.splitlines()[0], "gone: 1")
                withdrawn.rehearse(settings, Here())
                (place / "data/broken.db").write_bytes(b"SQLite format 3\x00" + b"junk" * 300)
                with self.assertRaises(run.Failure) as caught:
                    withdrawn.rehearse(settings, Here())
            self.assertIn("broken.db", caught.exception.short)


    def test_the_program_for_the_pi_asks_the_copy_to_count_its_chats(self):
        with tempfile.TemporaryDirectory() as folder:
            built = Path(folder) / "walle-backup.pyz"
            subprocess.run(["bash", str(ROOT / "scripts/household/backup/build.sh"), str(built)], check=True)
            with zipfile.ZipFile(built) as packed:
                carried = {name: packed.read(f"walle_backup/{name}") for name in ("inside.py", "messages.sql")}
            answer = json.dumps([[name, True, "", 1] for name in trial.CHECKS])
            box = unittest.mock.Mock(**{"run.return_value": answer})
            with unittest.mock.patch.object(trial.pkgutil, "get_data", lambda _package, name: carried[name]):
                trial.examine(unittest.mock.Mock(), box)
            with contextlib.closing(sqlite3.connect(Path(folder) / "state.db")) as db:
                db.executescript((Path(__file__).parent / "inside/chats.sql").read_text(encoding="utf-8"))
            self.assertEqual(inside.chats(folder, box.run.call_args.args[-1])[1], 3)


class ControlTest(unittest.TestCase):
    def run_step(self, script, *args, **settings):
        with tempfile.TemporaryDirectory() as root:
            lines = [
                line
                for line in (ROOT / "inventory/config.env.example").read_text(encoding="utf-8").splitlines()
                if line[:1] != "#"
            ]
            values = dict(line.split("=", 1) for line in lines if "=" in line)
            environment = {"HOME": root, "PATH": os.environ["PATH"], "XDG_RUNTIME_DIR": root}
            environment |= {name: value.strip('"') for name, value in values.items() if name.startswith("BACKUP_")}
            environment |= {name: "x" for name in values if not name.startswith("BACKUP_")}
            environment |= {"PI_HOST": "pi", "INSTANCE_HOST": "box", "INCUS_REMOTE": "pi", "PI_ADDRESS": "192.0.2.10"}
            environment |= {"PI_ADMIN_USER": "admin", "LOG_DIR": root, "INVENTORY_DIR": root, **settings}
            command = ["bash", str(ROOT / "scripts/household/backup" / script), *args]
            return subprocess.run(
                command, env=environment, capture_output=True, text=True, check=False, stdin=subprocess.DEVNULL
            )

    def test_wrong_values_are_refused_before_the_pi_is_asked(self):
        cases = {
            "BACKUP_DIR": ("", "relative", "/a b"),
            "BACKUP_KEEP_DAILY": ("", "0", "many", "201"),
            "BACKUP_KEEP_MONTHLY": ("7",),
            "BACKUP_SECOND": ("", "server", "u@s;id"),
            "BACKUP_NEWS": ("", "pigeon"),
            "BACKUP_NEWS_SERVER": ("",),
        }
        for name, values in cases.items():
            for value in values:
                with self.subTest(name=name, value=value):
                    done = self.run_step("run.sh", "now", **{name: value})
                    self.assertNotEqual(done.returncode, 0)
                    self.assertIn(name, done.stderr)

    def test_a_restore_without_a_real_day_is_refused(self):
        for date in ((), ("",), ("yesterday",), ("2026-12-21; id",)):
            with self.subTest(date):
                done = self.run_step("restore.sh", *date)
                self.assertNotEqual(done.returncode, 0)
                self.assertIn("DATE", done.stderr)

    def test_only_a_clear_no_skips_the_safety_copy(self):
        for value in ("yes", "No", "0"):
            with self.subTest(value):
                done = self.run_step("restore.sh", "2026-12-21", value)
                self.assertNotEqual(done.returncode, 0)
                self.assertIn("SAVE", done.stderr)

    def test_a_missing_month_and_a_missing_admin_are_named(self):
        self.assertIn("MONTH", self.run_step("run.sh", "fetch", "").stderr)
        self.assertIn("ADMIN", self.run_step("second.sh", "", BACKUP_SECOND="u@s").stderr)
