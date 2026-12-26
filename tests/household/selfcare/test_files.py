import signal
import subprocess
import sys
import time

from walle_selfcare import config
from walle_selfcare.store import COLUMNS, Store

from . import PROGRAM
from ._machine import FIRST
from ._rig import Rig, example, toml

WRITER = """
import sys, time
from pathlib import Path
from walle_selfcare.store import COLUMNS, Store
store = Store(Path(sys.argv[1]))
at = int(time.time())
print("ready", flush=True)
while True:
    at += 1
    store.add(dict.fromkeys(COLUMNS, 1) | {"at": at, "up": at})
    store.put("paused", [str(at)])
"""


class Config(Rig):
    def load(self, table, schema):
        """Args:
            table: nested dicts.
            schema: PI or LOOKOUT.

        Returns:
            The checked config.
        """
        self.write("some.toml", toml(table))
        return config.load(self.root / "some.toml", schema)

    def test_both_examples_load(self):
        for name, schema in (("pi", config.PI), ("lookout", config.LOOKOUT)):
            self.assertEqual(self.load(example(name), schema), example(name))

    def test_every_missing_key_is_named(self):
        for name, table in example("pi").items():
            keys = [(name, key) for key in table] if isinstance(table, dict) else []
            for path in [(name,), *keys]:
                with self.subTest(path):
                    broken = example("pi")
                    place = broken
                    for step in path[:-1]:
                        place = place[step]
                    del place[path[-1]]
                    with self.assertRaisesRegex(config.ConfigError, path[-1]):
                        self.load(broken, config.PI)

    def test_impossible_values_are_named(self):
        for table, key, value in (
            ("heat", "warm_off", 70),
            ("heat", "hot_on", 90),
            ("heat", "too_hot_minutes", 0),
            ("heat", "warm_on", True),
            ("containers", "pause", ["homeassistant"]),
            ("containers", "pause", ["--all"]),
            ("containers", "waits", [15, 5]),
            ("containers", "waits", []),
            ("network", "peers", ["-f", "192.0.2.7"]),
            ("network", "peers", ["192.0.2.7"]),
            ("network", "ways", []),
            ("network", "ways", ["default", "usb0"]),
            ("network", "router", "-f"),
            ("sign", "target", "-oProxyCommand=x@y"),
            ("message", "server", "http://matrix.example.org"),
            ("message", "quiet_minutes", 5),
            ("message", "room", "somewhere"),
        ):
            with self.subTest(key=key, value=value):
                broken = example("pi")
                broken[table][key] = value
                with self.assertRaisesRegex(config.ConfigError, key.split("_")[0]):
                    self.load(broken, config.PI)

    def test_an_unknown_key_and_a_missing_file_are_named(self):
        broken = example("pi") | {"akt": True}
        with self.assertRaisesRegex(config.ConfigError, "akt"):
            self.load(broken, config.PI)
        with self.assertRaisesRegex(config.ConfigError, "nowhere.toml"):
            config.load(self.root / "nowhere.toml", config.PI)


class ValueFile(Rig):
    def row(self, at):
        """Args:
            at: Unix time.

        Returns:
            A row of that minute.
        """
        return dict.fromkeys(COLUMNS, 0) | {"at": at, "boot": FIRST, "up": at}

    def test_keeps_seven_days(self):
        store = self.store()
        for hour in range(10 * 24):
            store.add(self.row(self.now + hour * 3600))
        rows = store.rows()
        self.assertEqual(rows[-1]["at"] - rows[0]["at"], 7 * 86400)

    def test_survives_a_kill_in_the_middle_of_writing(self):
        path = self.root / "var" / "values.db"
        for _ in range(5):
            words = [sys.executable, "-c", WRITER, str(path)]
            with subprocess.Popen(words, cwd=PROGRAM, stdout=subprocess.PIPE) as writer:
                writer.stdout.readline()
                time.sleep(0.15)
                writer.send_signal(signal.SIGKILL)
        store = Store(path)
        self.addCleanup(store.close)
        self.assertGreater(len(store.rows()), 5)
        self.assertTrue(store.get("paused"))
        self.assertFalse(path.with_suffix(".broken").exists())

    def test_a_damaged_file_is_set_aside(self):
        self.write("var/values.db", "damaged " * 1000)
        self.minute(50)
        self.minute(50)
        self.assertEqual(len(self.store().rows()), 2)
        self.assertTrue((self.root / "var" / "values.broken").exists())


class Check(Rig):
    def setUp(self):
        super().setUp()
        folder = self.root / "var/lib/incus/storage-pools/walle"
        folder.mkdir(parents=True)

    def test_a_good_machine_gets_one_test_message(self):
        self.assertEqual(self.finish("check")[0], 0)
        self.assertEqual(len(self.messages()), 1)

    def test_names_what_is_missing(self):
        for name, sign in (
            ("etc/token", "token"),
            ("etc/sign_key", "sign_key"),
            ("bin/vcgencmd", "vcgencmd"),
            ("containers/ollama", "ollama"),
            ("sys/class/thermal/thermal_zone0/temp", "temperature"),
            ("proc/net/route", "router"),
        ):
            with self.subTest(name):
                path = self.root / name
                away = path.rename(self.root / "away")
                status, _, complained = self.finish("check")
                away.rename(path)
                self.assertEqual(status, 1)
                self.assertIn(sign, complained)
        self.assertEqual(self.messages(), [])

    def test_names_a_disk_that_does_not_tell_its_errors(self):
        self.write("broken/btrfs", "")
        status, _, complained = self.finish("check")
        self.assertEqual(status, 1)
        self.assertIn("disk_errors", complained)
