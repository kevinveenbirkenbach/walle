import json
import os
import stat
import tempfile
import unittest
from datetime import UTC, datetime, timedelta
from pathlib import Path

from scripts.household.home.walle_home import policy
from scripts.household.home.wizard import zigbee
from scripts.household.home.wizard.book import Book, Safe, Secrets
from scripts.household.home.wizard.terminal import Stop

QUIET = {"from": "22:00", "to": "07:00"}
LINE = {"room": "kitchen", "name": "lamp", "rule": "alone"}
VAULT = """\
#!/usr/bin/env bash
[ -f "$3" ] || { echo "no password file" >&2; exit 1; }
case "$1" in
  encrypt) echo HIDDEN; base64 -w0 ;;
  decrypt) read -r mark; [ "$mark" = HIDDEN ] || exit 1; base64 -d ;;
esac
"""


class Folder(unittest.TestCase):
    def setUp(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.folder = Path(folder.name)


class BookTest(Folder):
    def setUp(self):
        super().setUp()
        self.path = self.folder / "home" / "policy.yml"
        self.book = Book(self.path)
        self.book.begin(QUIET)

    def test_a_new_policy_lets_walle_switch_nothing(self):
        fresh = policy.load(self.path)
        self.assertEqual(fresh.stages, {"lamps": False, "sockets": False})
        self.assertIsNone(fresh.chat)
        self.assertEqual(fresh.quiet, ("22:00", "07:00"))

    def test_only_the_owner_can_read_it(self):
        self.assertEqual(stat.S_IMODE(os.stat(self.path).st_mode), 0o600)

    def test_what_the_owner_wrote_by_hand_stays(self):
        self.path.write_text(self.book.text + "# my own note\n")
        self.book.open()
        self.book.put("zha:1", LINE, [])
        self.assertIn("# my own note", self.book.text)
        self.assertEqual(policy.load(self.path).devices["zha:1"].name, "lamp")

    def test_a_second_device_with_the_same_name_is_not_written(self):
        self.book.put("zha:1", LINE, [])
        before = self.book.text
        with self.assertRaises(policy.PolicyError):
            self.book.put("zha:2", LINE, [])
        self.assertEqual(self.book.text, before)
        self.book.put("zha:2", LINE | {"name": "strip"}, [])
        self.assertEqual(len(policy.load(self.path).devices), 2)

    def test_names_that_yaml_reads_as_something_else_stay_text(self):
        self.book.put("zha:1", LINE | {"name": "on", "room": "12"}, [])
        entry = policy.load(self.path).devices["zha:1"]
        self.assertEqual((entry.name, entry.room), ("on", "12"))

    def test_sockets_cannot_come_before_lamps(self):
        with self.assertRaises(policy.PolicyError):
            self.book.stage("sockets")


class SecretsTest(Folder):
    def setUp(self):
        super().setUp()
        vault = self.folder / "vault"
        vault.write_text(VAULT)
        vault.chmod(0o700)
        self.password = self.folder / "password"
        self.password.touch()
        self.safe = Safe(str(vault), str(self.password))
        self.path = self.folder / "home" / "secrets.yml"
        self.secrets = Secrets(self.safe, self.path)

    def test_the_token_is_made_once_and_never_lies_open(self):
        token = self.secrets.token()
        self.assertEqual(self.secrets.token(), token)
        self.assertNotIn(token, self.path.read_text())

    def test_a_lost_file_means_that_the_chat_is_asked_again(self):
        self.assertIsNone(self.secrets.chat_token)
        self.secrets.matrix("good")
        self.assertEqual(self.secrets.chat_token, "good")

    def test_home_assistant_never_gets_walles_token(self):
        self.secrets.matrix("matrix-token")
        given = json.loads(self.secrets.for_home())
        self.assertNotIn(self.secrets.token(), given.values())
        self.assertEqual(given["matrix"], "matrix-token")

    def test_a_missing_file_and_a_missing_password_are_named(self):
        with self.assertRaisesRegex(Stop, "gone.json"):
            self.safe.read(self.folder / "gone.json")
        self.password.unlink()
        with self.assertRaisesRegex(Stop, "secrets.yml"):
            self.secrets.token()
        self.assertFalse(self.path.exists())


class NetworkTest(unittest.TestCase):
    now = datetime(2026, 6, 1, tzinfo=UTC)

    def copy(self, days: int, key: str, counter: int) -> dict:
        made = self.now - timedelta(days=days)
        info = {
            "network_key": {"key": key, "tx_counter": counter},
            "extended_pan_id": "1",
        }
        return {"backup_time": made.isoformat(), "network_info": info}

    def counter(self, saved: dict, listed: list[dict]) -> int:
        text = zigbee.freshest(json.dumps(saved), listed, self.now)
        return json.loads(text)["network_info"]["network_key"]["tx_counter"]

    def test_the_counter_is_ahead_of_all_that_the_old_stick_sent(self):
        a_day = 24 * 60 * 60 // 15
        for days in (0, 1, 30, 400):
            with self.subTest(days):
                sent = 1000 + (days + 1) * a_day
                self.assertGreater(self.counter(self.copy(days, "a", 1000), []), sent)

    def test_the_newest_copy_of_the_same_network_wins(self):
        saved = self.copy(100, "a", 5)
        listed = [self.copy(2, "a", 7_000_000), self.copy(1, "b", 90_000_000)]
        found = self.counter(saved, listed)
        self.assertGreater(found, 7_000_000)
        self.assertLess(found, 8_000_000)


if __name__ == "__main__":
    unittest.main()
