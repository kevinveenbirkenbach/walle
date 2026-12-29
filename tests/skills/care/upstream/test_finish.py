from walle_upstream import report
from walle_upstream.inventory import point_to, read
from walle_upstream.outside.shell import Refused

from .stubs._bench import FORK, GREEN, ORIGINAL, SENT, SITE, Bench


class Finish(Bench):
    def setUp(self):
        super().setUp()
        self.first = self.ready(25)
        self.run_once()

    def inventory(self):
        return (self.folder / "walle.yml").read_text(encoding="utf-8")

    def test_released_as_one_new_commit_or_as_a_merge(self):
        for squash in (True, False):
            with self.subTest(squash=squash):
                self.setUp()
                self.squash = squash
                self.accept()
                self.release("v1.1.0")
                self.assert_told(self.run_once(), report.BACK)
                self.assertIn(f'url: "{SITE}{ORIGINAL}"\n', self.inventory())
                self.assertNotIn("clock", self.branches())
                self.assertEqual(self.run_once(), "")

    def test_merged_without_a_release(self):
        self.release("v1.0.0")
        self.accept()
        self.assert_told(self.run_once(), report.MERGED)
        self.assertEqual(self.run_once(), "")
        self.assertIn("clock", self.branches())
        self.assertIn(self.first, self.inventory())

    def test_newer_commits_after_the_merge_keep_the_branch(self):
        self.accept()
        self.release("v1.1.0")
        self.commit("fork", "clock", {"clock.html": "tock\n"})
        self.assert_told(self.run_once(), report.LATE)
        self.assertIn("clock", self.branches())
        self.assertIn(self.first, self.inventory())

    def test_a_list_that_says_merged_is_asked_again(self):
        self.accept()
        self.release("v1.1.0")
        store = self.store()
        store["pulls"][0]["merged"] = False
        self.store(pulls=store["pulls"])
        self.assertEqual(self.run_once(), "")
        self.assertIn("clock", self.branches())

    def test_the_inventory_stays_while_something_waits(self):
        self.commit_on(self.first, "fork", "second", {"b.html": "b\n"})
        self.at_home(self.head("second"), 1)
        self.accept()
        self.release("v1.1.0")
        text = self.run_once()
        self.assert_told(text, report.DELETED)
        self.assert_not_told(text, report.BACK)
        self.assertIn(self.head("second"), self.inventory())
        self.assertNotIn("clock", self.branches())

    def test_a_release_that_holds_more_than_ran_at_home(self):
        self.commit("fork", SENT, {"b.html": "b\n"})
        self.accept()
        self.release("v1.1.0")
        self.assert_told(self.run_once(), report.BACK)
        self.assertIn('version: "v1.1.0"', self.inventory())
        self.assertEqual([name for name in self.branches() if "clock" in name], [])

    def test_a_file_that_only_a_merge_at_home_holds(self):
        desk = self.top / "desk" / FORK
        self.commit("fork", "home", {"b.html": "b\n"})
        self.git(desk, "reset", "--quiet", "--hard", "HEAD^")
        self.git(desk, "merge", "--quiet", "--no-ff", "--no-commit", self.first)
        (desk / "only-at-home.html").write_text("mine\n", encoding="utf-8")
        self.git(desk, "add", ".")
        self.git(desk, "commit", "--quiet", "-m", "join")
        self.git(desk, "push", "--quiet", "fork", "HEAD:refs/heads/joined")
        self.at_home(self.head("joined"), 1)
        self.accept()
        self.release("v1.1.0")
        self.run_once()
        self.assertNotIn("v1.1.0", self.inventory())

    def test_a_branch_walle_deleted_himself(self):
        self.accept()
        self.git(self.top / "desk" / FORK, "push", "--quiet", "fork", ":refs/heads/clock")
        self.assert_told(self.run_once(), report.MERGED)
        self.release("v1.1.0")
        self.assert_told(self.run_once(), report.BACK)

    def test_the_second_half_at_home_goes_back_later(self):
        second = self.commit_on(self.first, "fork", "second", {"b.html": "b\n"})
        self.at_home(second, 1)
        self.accept()
        self.release("v1.1.0")
        self.run_once()
        self.at_home(self.first, 0)
        self.assert_told(self.run_once(), report.BACK)

    def test_an_older_release_that_becomes_the_newest(self):
        self.release("v1.0.1")
        self.at_home(self.commit_on(self.first, "fork", "second", {"b.html": "b\n"}), 1)
        self.accept()
        self.release("v1.1.0")
        self.run_once()
        self.store(releases={ORIGINAL: "v1.0.1"})
        self.at_home(self.first, 0)
        self.assertEqual(self.run_once(), "")
        self.assertIn(self.first, self.inventory())

    def test_a_pin_walle_wrote_during_the_run(self):
        [entry] = read([self.folder / "walle.yml"])
        self.at_home("a" * 40, 0)
        with self.assertRaises(Refused):
            point_to(entry, f"{SITE}{ORIGINAL}", "v1.1.0")
        self.assertIn("a" * 40, self.inventory())

    def test_a_release_with_a_name_that_is_a_command(self):
        before = self.inventory()
        self.accept()
        self.release("v1{{lookup(dict(pipe=0)|first,dict(id=0)|first)}}")
        self.assert_told(self.run_once(), report.ODD_RELEASE)
        self.assertEqual((self.inventory(), "clock" in self.branches()), (before, True))

    def test_offline_between_the_inventory_and_the_branch(self):
        self.accept()
        self.run_once()
        self.release("v1.1.0")
        self.offline("push")
        self.assert_told(self.run_once(), report.CUT_OFF)
        self.assertIn("v1.1.0", self.inventory())
        self.assertIn("clock", self.branches())
        self.online()
        self.assert_told(self.run_once(), report.DELETED)
        self.assertNotIn("clock", self.branches())

    def test_closed_without_a_merge_is_named_once_and_left_alone(self):
        self.close()
        self.assert_told(self.run_once(), report.CLOSED)
        self.assertEqual(self.run_once(), "")
        newer = self.commit("fork", "clock", {"clock.html": "tock\n"})
        self.checks(newer, GREEN)
        self.at_home(newer, 30)
        self.assertEqual(self.run_later(48), "")
        self.assertEqual(len(self.pulls()), 1)
        self.assertIn("clock", self.branches())

    def test_a_fork_the_inventory_left_still_gets_news(self):
        self.accept()
        self.release("v1.1.0")
        self.run_once()
        theirs = self.git(self.top / "github" / ORIGINAL, "rev-parse", "main")
        self.checks(theirs, GREEN)
        self.run_once()
        self.run_once()
        self.assertEqual(self.head("main"), theirs)
        self.assertEqual(self.store()["repos"][FORK]["parent"], ORIGINAL)
