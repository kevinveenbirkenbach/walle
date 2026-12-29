import contextlib
import dataclasses
import datetime
import io
import json
import os
import sys
import tempfile
import threading
import unittest
import unittest.mock
from collections import namedtuple
from http.server import BaseHTTPRequestHandler, HTTPServer
from pathlib import Path

from scripts.household.backup.pi.walle_backup import cli, config, news, repo, run
from scripts.household.backup.pi.walle_backup.config import FIRST, Config
from scripts.household.backup.pi.walle_backup.run import Failure
from tests.household.backup._bench import Bench

NOW = datetime.datetime(2026, 12, 21, 10, 0, tzinfo=datetime.UTC)
CONFIG = Config(
    "box",
    "project",
    "/nowhere",
    "/data",
    "postgres",
    7,
    4,
    6,
    "copies@server",
    22,
    "matrix",
    "http://127.0.0.1:1",
    "!r:x",
)


def ago(**span: float) -> str:
    return (NOW - datetime.timedelta(**span)).isoformat()


def there(**span: float) -> dict:
    return {"reached": ago(**span), "newest": ago(**span), "damaged": [], "why": ""}


def trial(**span: float) -> dict:
    return {"at": ago(**span), "passed": ago(**span), "ok": True, "why": ""}


def healthy() -> dict:
    return FIRST | {
        "installed": ago(days=300),
        "newest": ago(hours=12),
        "second": there(hours=12),
        "trial": trial(days=20),
        "night": {"at": ago(hours=12), "ok": True, "why": ""},
    }


class ProblemsTest(unittest.TestCase):
    def names(self, state):
        with unittest.mock.patch.object(news, "disk_problem", return_value={}):
            return set(news.problems(CONFIG, state, NOW))

    def test_a_healthy_backup_is_silent(self):
        self.assertEqual(self.names(healthy()), set())

    def test_each_limit_is_told_only_when_it_is_passed(self):
        cases = {
            "copy": ({"newest": ago(hours=35)}, {"newest": ago(hours=37)}),
            "second": ({"second": there(hours=71)}, {"second": there(hours=73)}),
            "trial": ({"trial": trial(days=39)}, {"trial": trial(days=41)}),
        }
        for name, (fine, late) in cases.items():
            with self.subTest(name):
                self.assertEqual(self.names(healthy() | fine), set())
                self.assertEqual(self.names(healthy() | late), {name})

    def test_a_failed_test_a_full_disk_and_damage_there_are_told(self):
        self.assertEqual(self.names(healthy() | {"trial": trial(days=1) | {"ok": False}}), {"trial"})
        self.assertEqual(
            self.names(healthy() | {"second": there(hours=1) | {"damaged": ["data/ab"]}}), {"second-damaged"}
        )
        self.assertEqual(self.names(healthy() | {"cut": ago(hours=1)}), {"cut"})
        self.assertEqual(self.names(healthy() | {"stuck": "x"}), {"stuck"})
        self.assertEqual(self.names(healthy() | {"deletions": {"why": "x"}}), {"deletions"})
        self.assertEqual(self.names(healthy() | {"reset": ago(hours=1)}), {"reset"})
        self.assertEqual(self.names(healthy() | {"reset": ago(days=4)}), set())
        self.assertEqual(self.names(healthy() | {"lost": ["2026-11"]}), {"lost"})
        self.assertEqual(self.names(healthy() | {"many": "x"}), {"many"})
        self.assertEqual(self.names(healthy() | {"unsearched": ago(days=2)}), set())
        self.assertEqual(self.names(healthy() | {"unsearched": ago(days=4)}), {"unsearched"})
        self.assertEqual(self.names(healthy() | {"worn": {"at": ago(days=1), "files": 1, "copies": 0}}), {"worn"})
        self.assertEqual(self.names(healthy() | {"worn": {"at": ago(days=4), "files": 1, "copies": 0}}), set())

    def test_a_test_that_did_not_end_and_a_copy_from_the_future_are_told(self):
        self.assertEqual(self.names(healthy() | {"testing": ago(hours=7)}), set())
        self.assertEqual(self.names(healthy() | {"testing": ago(hours=9)}), {"testing"})
        self.assertEqual(self.names(healthy() | {"newest": ago(days=-3)}), {"clock"})

    def test_a_backup_that_never_ran_is_told_after_the_same_time(self):
        self.assertEqual(self.names(FIRST | {"installed": ago(hours=35)}), set())
        self.assertEqual(self.names(FIRST | {"installed": ago(days=50)}), {"copy", "second", "trial"})

    def test_no_second_place_means_no_word_about_it(self):
        alone = dataclasses.replace(CONFIG, second="none")
        old = FIRST | {"installed": ago(days=50)}
        with unittest.mock.patch.object(news, "disk_problem", return_value={}):
            self.assertEqual(set(news.problems(alone, old, NOW)), {"copy", "trial"})


class DiskTest(unittest.TestCase):
    def test_a_missing_or_full_disk_is_a_problem(self):
        with tempfile.TemporaryDirectory() as name:
            folder = Path(name)
            self.assertEqual(set(news.disk_problem(folder / "away")), {"gone"})
            self.assertEqual(set(news.disk_problem(folder)), {"gone"})
            (folder / "config").touch()
            with unittest.mock.patch.object(news.shutil, "disk_usage", side_effect=OSError("Input/output error")):
                self.assertEqual(set(news.disk_problem(folder)), {"gone"})
            for free, found in ((9, {"disk"}), (11, set())):
                usage = namedtuple("usage", "total free")(100, free)
                with self.subTest(free=free), unittest.mock.patch.object(news.shutil, "disk_usage", return_value=usage):
                    self.assertEqual(set(news.disk_problem(folder)), found)


class Taker(BaseHTTPRequestHandler):
    status = 200

    def _take(self):
        body = json.loads(self.rfile.read(int(self.headers["Content-Length"])))
        self.server.taken.append((self.path, self.headers.get("Authorization"), body))
        self.send_response(self.server.status)
        self.end_headers()

    do_PUT = do_POST = _take

    def log_message(self, *args):
        return


class ReportTest(unittest.TestCase):
    def setUp(self):
        self.server = HTTPServer(("127.0.0.1", 0), Taker)
        self.server.taken, self.server.status = [], 200
        threading.Thread(target=self.server.serve_forever, daemon=True).start()
        self.addCleanup(self.server.server_close)
        self.addCleanup(self.server.shutdown)
        home = tempfile.TemporaryDirectory()
        self.addCleanup(home.cleanup)
        (Path(home.name) / "news_token").write_text("invented-token\n", encoding="utf-8")
        address = f"http://127.0.0.1:{self.server.server_port}"
        self.config = dataclasses.replace(CONFIG, folder=home.name, news_server=address)
        self.state = healthy() | {"newest": ago(hours=50)}
        for target in (
            unittest.mock.patch.object(news, "HOME", Path(home.name)),
            unittest.mock.patch.object(news, "TELEGRAM", address),
            unittest.mock.patch.object(news, "disk_problem", return_value={}),
            unittest.mock.patch.object(news, "note", side_effect=self.state.update),
        ):
            target.start()
            self.addCleanup(target.stop)

    def test_a_lasting_problem_is_told_once_and_again_after_it_was_gone(self):
        for _ in range(3):
            news.report(self.config, self.state, NOW)
        self.assertEqual(len(self.server.taken), 1)
        self.state["newest"] = ago(hours=1)
        news.report(self.config, self.state, NOW)
        self.state["newest"] = ago(hours=50)
        news.report(self.config, self.state, NOW)
        self.assertEqual(len(self.server.taken), 2)

    def test_a_problem_that_lasts_is_told_again_after_a_week(self):
        self.state["cut"] = ""
        for days, count in ((0, 1), (6, 1), (8, 2), (9, 2)):
            news.report(self.config, self.state, NOW + datetime.timedelta(days=days))
            self.assertEqual(len([taken for taken in self.server.taken if "No good copy" in taken[2]["body"]]), count)

    def test_a_reason_that_can_name_a_person_or_the_server_stays_on_the_pi(self):
        self.state["lost"] = ["2026-10"]
        self.state["stuck"] = "cp: notes/Robin.md"
        self.state["night"] = {"at": "", "ok": False, "why": "restic: notes/Kim.md"}
        self.state["trial"] |= {"ok": False, "why": "not searched: notes/Alex.md"}
        self.state["second"] = there(days=5) | {"why": "ssh: host.example.org"}
        news.report(self.config, self.state, NOW)
        text, shown = self.server.taken[0][2]["body"], news.status(self.config, self.state, NOW)
        self.assertIn("2026-10", text)
        for secret in ("Robin", "Kim", "Alex", "host.example.org"):
            with self.subTest(secret):
                self.assertNotIn(secret, text)
                self.assertIn(secret, shown)

    def test_the_night_stays_quiet_and_the_morning_tells(self):
        news.report(self.config, self.state, NOW.replace(hour=3))
        self.assertEqual(self.server.taken, [])
        news.report(self.config, self.state, NOW.replace(hour=8))
        self.assertEqual(len(self.server.taken), 1)

    def test_a_refused_message_is_tried_again_and_shows_no_token(self):
        self.server.status = 500
        with self.assertRaises(Failure) as caught:
            news.report(self.config, self.state, NOW)
        self.assertNotIn("invented-token", str(caught.exception))
        self.assertIn("500", news.status(self.config, self.state, NOW))
        self.server.status = 200
        news.report(self.config, self.state, NOW)
        self.assertEqual(len(self.server.taken), 2)
        self.assertNotIn("500", news.status(self.config, self.state, NOW))

    def test_both_messengers_get_the_text_at_their_own_address(self):
        news.tell(self.config, "hello")
        news.tell(dataclasses.replace(self.config, news="telegram", news_to="42"), "hello")
        (path, authorization, body), (other_path, _, other) = self.server.taken
        self.assertTrue(path.startswith("/_matrix/client/v3/rooms/%21r%3Ax/send/m.room.message/"))
        self.assertEqual((authorization, body["body"]), ("Bearer invented-token", "hello"))
        self.assertEqual((other_path, other), ("/botinvented-token/sendMessage", {"chat_id": "42", "text": "hello"}))


class WatchTest(Bench):
    def test_a_messenger_or_a_restore_in_trouble_keeps_nothing_else_from_its_work(self):
        away = dataclasses.replace(self.config, second="u@s")
        self.swap(run, "LOCK", self.place / "lock")
        send = self.swap(cli.second, "send", unittest.mock.Mock())
        report = self.swap(cli.news, "report", unittest.mock.Mock(side_effect=Failure("matrix was not reached")))
        self.swap(cli, "settle", unittest.mock.Mock(side_effect=Failure("no space")))
        self.swap(cli.withdrawn, "collect", unittest.mock.Mock(side_effect=OSError(5, "Input/output error")))
        config.note({"unsent": True})
        said = cli.watch(away)
        self.assertEqual((report.called, send.called), (True, True))
        self.assertIn("matrix was not reached", said)
        self.assertIn("Input/output error", said)
        config.note({"unsent": False})
        send.reset_mock()
        cli.watch(away)
        send.assert_not_called()


class StateTest(Bench):
    def setUp(self):
        super().setUp()
        self.swap(run, "LOCK", self.place / "lock")
        self.swap(cli, "settle", unittest.mock.Mock())
        self.swap(news, "AWAKE", range(24))
        self.tell = self.swap(news, "tell", unittest.mock.Mock())
        self.state = self.place / "var/state.json"
        self.talking = dataclasses.replace(self.config, news="matrix")

    def step(self, name):
        return cli.run(self.talking, cli.parser().parse_args([name]))

    def test_a_damaged_or_lost_state_file_stops_no_copy_and_is_told(self):
        copy = self.swap(cli.night, "night", unittest.mock.Mock(return_value="OK"))
        self.state.parent.mkdir()
        for content in ("\0" * 90, "[]", '{"installed": "2026-1#-01"}', '{"newest": 7, "told": {"disk": 7}}', ""):
            with self.subTest(content):
                self.state.write_text(content, encoding="utf-8")
                self.assertEqual(self.step("night"), "OK")
                self.step("watch")
                self.assertIn("start over", self.tell.call_args.args[1])
                self.tell.reset_mock()
                self.assertEqual(self.state.with_name(config.ASIDE).read_text(encoding="utf-8"), content)
        self.assertEqual(copy.call_count, 5)
        self.state.unlink()
        self.step("watch")
        self.assertIn("start over", self.tell.call_args.args[1])

    def test_a_first_install_and_a_healthy_state_file_are_no_problem(self):
        self.swap(cli, "Box", lambda *_: self.box)
        self.swap(cli, "set_up", lambda _folder: [])
        self.step("prepare")
        first = config.read_state()
        self.assertTrue(first["installed"])
        self.step("watch")
        self.assertEqual((config.read_state()["installed"], config.read_state()["reset"]), (first["installed"], ""))

    def test_a_new_install_creates_the_folder_only_in_a_place_that_is_there(self):
        self.swap(cli, "Box", lambda *_: self.box)
        self.swap(cli, "set_up", lambda _folder: [])
        for place, there in ((self.place / "disk/copies", False), (self.place / "more", True)):
            with self.subTest(there=there):
                self.talking = dataclasses.replace(self.talking, folder=str(place))
                with contextlib.nullcontext() if there else self.assertRaises(Failure):
                    self.step("prepare")
                self.assertEqual(place.is_dir(), there)

    def test_a_restic_that_cannot_change_a_date_is_refused_before_there_are_settings(self):
        self.addCleanup(os.umask, os.umask(0o077))
        self.swap(sys, "argv", ["walle-backup", "fits"])
        for said, taken in (
            ("restic 0.16.4 compiled with go1.21.6 on linux/arm64\n", False),
            ("restic 0.9.6\n", False),
            ("command not found\n", False),
            ("restic 0.17.0 compiled with go1.23.0 on linux/arm64\n", True),
            ("restic 1.0.0\n", True),
        ):
            with self.subTest(said):
                answer = self.swap(repo, "call", unittest.mock.Mock(return_value=said))
                heard = io.StringIO()
                with contextlib.redirect_stderr(heard), contextlib.nullcontext() if taken else self.assertRaises(SystemExit):
                    cli.main()
                self.assertEqual("needs restic 0.17" in heard.getvalue(), not taken)
                self.assertEqual(answer.call_args.args[0], ["restic", "version"])


del Bench
