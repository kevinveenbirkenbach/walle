import fcntl
import os
from pathlib import Path
from unittest import mock

from walle_upstream import report

from .stubs._bench import FORK, GREEN, ORIGINAL, ROLE, SITE, Bench


def tree(folder):
    kept = (path for path in Path(folder).rglob("*") if path.is_file() and "clones" not in path.parts)
    return {path: path.read_bytes() for path in kept if path.name not in {"gh.json", "lock"}}


class EveryRun(Bench):
    def test_a_dry_run_says_it_and_changes_nothing(self):
        self.ready(25)
        self.commit("original", "main", {"news.md": "news\n"})
        before = tree(self.top)
        text = self.dry_run()
        self.assertIn("feat: a clock on the page", text)
        self.assert_told(text, report.NEWS_TRIED)
        self.assertEqual((tree(self.top), self.store()["pulls"]), (before, []))

    def test_a_dry_run_after_the_release(self):
        self.ready(25)
        self.run_once()
        self.accept()
        self.release("v1.1.0")
        before = tree(self.top)
        self.assert_told(self.dry_run(), report.DELETED)
        self.assertEqual(tree(self.top), before)

    def test_a_dry_run_with_nothing_to_do(self):
        self.write("walle.yml", "users: {}\n")
        self.assertEqual((self.dry_run() == "", self.store()["pulls"]), (False, []))

    def test_only_one_of_two_runs_works(self):
        self.ready(25)
        with (self.folder / "lock").open("a", encoding="utf-8") as lock:
            fcntl.flock(lock, fcntl.LOCK_EX)
            done = self.program("run")
        self.assertEqual((done.returncode, done.stdout, self.pulls()), (0, "", []))
        self.assertNotEqual(done.stderr, "")

    def test_the_switch_of_the_owner(self):
        self.ready(60)
        self.program("off")
        done = self.program("run")
        self.assertEqual((done.returncode, done.stdout, self.store()["calls"]), (0, "", []))
        self.program("on")
        self.assertIn("/pull/1", self.program("run").stdout)

    def test_a_commit_nobody_has_any_more(self):
        self.ready(25)
        self.at_home("f" * 40, 25)
        self.assert_told(self.run_once(), report.LOST)
        self.assertEqual((self.run_once(), self.pulls()), ("", []))

    def test_a_fork_that_is_gone_stops_no_other(self):
        self.ready(25)
        self.role, self.fork = "web-app-gone", "wallededomo/gone"
        self.at_home("a" * 40, 25)
        text = self.run_once()
        self.assert_told(text, report.GONE)
        self.assert_told(text, report.OPENED)
        self.assertEqual(self.run_once(), "")

    def test_a_role_of_somebody_else_is_nobody_s_business(self):
        self.fork = ORIGINAL
        self.at_home("v1.0.0", 25)
        self.assertEqual(self.run_once(), "")
        self.assertEqual([call for call in self.store()["calls"] if "repos/" in call[-1]], [])

    def test_a_login_that_ended_is_one_task(self):
        self.ready(25)
        for text in ("gh: Bad credentials [open](https://evil.example) (HTTP 401)", "To get started with GitHub CLI, please run:  gh auth login"):
            with self.subTest(text=text):
                self.store(calls=[], trouble={"at": 1, "text": text})
                said = self.run_once()
                self.assert_told(said, report.TURNED_AWAY)
                self.assertNotIn("https://evil", said)
                self.store(calls=[], trouble={"at": 1, "text": text})
                self.assertEqual((self.run_once(), self.pulls()), ("", []))
                (self.folder / "journal.json").unlink()
        self.assert_told(self.run_once(), report.OPENED)

    def test_a_program_that_is_missing_is_named(self):
        self.ready(25)
        (self.top / "git only").mkdir()
        (self.top / "git only" / "git").symlink_to(self.top / "bin" / "git")
        with mock.patch.dict(os.environ, PATH=str(self.top / "git only")):
            done = self.program("run")
        self.assertEqual((done.returncode, done.stdout, done.stderr), (2, "", "gh is missing\n"))

    def test_a_copy_a_power_cut_broke(self):
        self.ready(25)
        self.dry_run()
        copy = self.folder / "clones" / f"{FORK.replace('/', '__')}.git"
        for path in (copy / "objects").rglob("*"):
            if path.is_file():
                path.chmod(0o600)
                path.write_bytes(b"")
        self.assert_told(self.run_once(), report.OPENED)

    def test_a_lock_a_power_cut_left_in_the_copy(self):
        self.ready(25)
        self.dry_run()
        (self.folder / "clones" / f"{FORK.replace('/', '__')}.git" / "packed-refs.lock").touch()
        self.assert_told(self.run_once(), report.OPENED)


class Inventory(Bench):
    def test_everything_but_two_values_stays_as_it_was(self):
        self.ready(25)
        text = (self.folder / "walle.yml").read_text(encoding="utf-8")
        text = text.replace(f"{SITE}{FORK}", f'"{SITE}{FORK}.git"').replace("users: {}", "key: !vault |\n  source:\n    url: x\nusers: {}")
        self.write("walle.yml", text)
        self.run_once()
        self.accept()
        self.release("v1.1.0")
        self.run_once()
        after = text.replace(f"{SITE}{FORK}", f"{SITE}{ORIGINAL}").replace(self.pulls()[0]["sha"], '"v1.1.0"')
        self.assertEqual((self.folder / "walle.yml").read_text(encoding="utf-8"), after)

    def test_a_form_it_does_not_understand_stops_the_run(self):
        for source in ("source: {url: x, version: y}", "source:\n      url: x", "source:\n      url: x y\n      version: z"):
            with self.subTest(source=source):
                self.write("walle.yml", f"applications:\n  {ROLE}:\n    {source}\n")
                self.assertEqual(self.program("run").returncode, 2)

    def test_the_small_file_counts_like_the_inventory(self):
        head = self.ready(25)
        text = (self.folder / "walle.yml").read_text(encoding="utf-8")
        self.write("walle.yml", "users: {}\n")
        self.write("forks.yml", text)
        self.assertIn(head, text)
        self.checks(head, GREEN)
        self.assert_told(self.run_once(), report.OPENED)
