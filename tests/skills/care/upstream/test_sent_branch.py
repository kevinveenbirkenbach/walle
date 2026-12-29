from walle_upstream import report, rules

from .stubs._bench import FORK, GREEN, ORIGINAL, SENT, SITE, Bench

TURNED_DOWN = report.UNFIT[rules.TURNED_DOWN]


class SentBranch(Bench):
    def setUp(self):
        super().setUp()
        self.first = self.ready(25)
        self.later = self.unpushed("clock", {"clock.html": "Rumpelstilz\n"})

    def shown(self):
        return [self.head(pull["branch"]) for pull in self.pulls()]

    def test_the_pull_request_comes_from_a_branch_of_the_program(self):
        self.run_once()
        self.assertEqual((self.pulls()[0]["branch"], self.shown()), (SENT, [self.first]))

    def test_a_push_before_the_last_look_opens_nothing(self):
        self.meanwhile(" ls-remote ", self.pushing(self.later, "clock"))
        self.run_once()
        self.assert_happened()
        self.assertEqual((self.pulls(), SENT in self.branches()), ([], False))

    def test_a_push_between_the_last_look_and_the_opening_shows_nothing_unjudged(self):
        for at in ("refs/heads/upstream-send/", "--method POST"):
            with self.subTest(at=at):
                self.setUp()
                self.meanwhile(at, self.pushing(self.later, "clock"))
                self.run_once()
                self.assert_happened()
                self.assertEqual((self.shown(), self.head("clock")), ([self.first], self.later))
                self.run_later(30)
                self.assertEqual(self.shown(), [self.first])

    def another(self):
        """
        Returns:
            Two more commits after the opening: one that may go, and one that lies on the desk only.
        """
        self.run_once()
        second = self.commit("fork", "clock", {"clock.html": "tock\n"})
        self.checks(second, GREEN)
        self.at_home(second, 0)
        return second, self.unpushed("clock", {"clock.html": "Rumpelstilz\n"})

    def test_a_push_before_the_last_look_moves_nothing(self):
        _, third = self.another()
        self.meanwhile(" ls-remote ", self.pushing(third, "clock"))
        self.run_later(25)
        self.assert_happened()
        self.assertEqual((self.shown(), self.head("clock")), ([self.first], third))

    def test_a_push_between_the_last_look_and_a_new_text_shows_nothing_unjudged(self):
        second, third = self.another()
        self.meanwhile(f"{second}:refs/heads/upstream-send/", self.pushing(third, "clock"))
        self.run_later(25)
        self.assert_happened()
        self.assertEqual((self.shown(), self.head("clock")), ([second], third))

    def test_somebody_else_moves_the_branch_right_before_the_program_does(self):
        second, strange = self.another()
        self.meanwhile(f"{second}:refs/heads/upstream-send/", self.pushing(strange, SENT))
        self.assert_told(self.run_later(25), report.REFUSED)
        self.assert_happened()
        self.assertEqual(self.shown(), [strange])
        self.assert_told(self.run_later(25), report.MOVED)
        self.assertEqual(self.shown(), [second])

    def test_somebody_else_moves_the_branch_at_the_opening(self):
        self.meanwhile("--method POST", self.pushing(self.later, SENT))
        self.assert_told(self.run_once(), report.MOVED)
        self.assert_happened()
        self.run_once()
        self.assertEqual(self.shown(), [self.first])

    def test_somebody_else_moves_the_branch_later(self):
        self.run_once()
        self.fault(0)
        self.git(self.top / "desk" / FORK, *map(str, self.pushing(self.commit("fork", "other", {"b.html": "b\n"}), SENT)[3:]))
        self.assert_told(self.run_once(), report.MOVED)
        self.assertEqual(self.run_once(), "")
        self.run_later(25)
        self.assertEqual(self.shown(), [self.first])

    def test_a_branch_walle_wrote_anew(self):
        self.run_once()
        desk = self.top / "desk" / FORK
        self.git(desk, "checkout", "--quiet", "--detach", self.first)
        self.git(desk, "commit", "--quiet", "--amend", "-m", "feat: a better clock")
        self.git(self.top / "github" / FORK, "fetch", "--quiet", str(desk), "+HEAD:refs/heads/clock")
        anew = self.head("clock")
        self.checks(anew, GREEN)
        self.at_home(anew, 0)
        self.run_later(25)
        self.assertEqual((self.shown(), self.pulls()[0]["title"]), ([anew], "feat: a better clock"))

    def test_a_branch_without_a_pull_request_goes_when_the_change_goes(self):
        self.store(refuse=self.message)
        self.run_once()
        self.assertIn(SENT, self.branches())
        self.git(self.top / "github" / FORK, "update-ref", "-d", "refs/heads/clock")
        self.run_once()
        self.assertNotIn(SENT, self.branches())


class InTheEnd(Bench):
    def setUp(self):
        super().setUp()
        self.first = self.ready(25)
        self.run_once()

    def test_a_push_right_before_the_branches_are_deleted(self):
        later = self.unpushed("clock", {"clock.html": "tock\n"})
        self.accept()
        self.release("v1.1.0")
        self.meanwhile("--atomic", self.pushing(later, "clock"))
        self.assert_told(self.run_once(), report.REFUSED)
        self.assert_happened()
        self.assertEqual((self.head("clock"), self.head(SENT)), (later, self.first))

    def test_a_closed_change_under_another_name(self):
        self.close()
        self.run_once()
        self.git(self.top / "github" / FORK, "branch", "new-name", self.first)
        self.assert_stays_closed()

    def test_a_branch_that_holds_a_commit_of_a_closed_change(self):
        second = self.commit("fork", "clock", {"b.html": "b\n"})
        self.git(self.top / "github" / FORK, "update-ref", f"refs/heads/{SENT}", second)
        self.close()
        self.run_once()
        self.commit_on(self.first, "fork", "new-name", {"c.html": "c\n"})
        self.assert_stays_closed()

    def test_a_copy_of_a_closed_commit(self):
        self.close()
        self.commit("fork", "new-name", {"a.html": "a\n"})
        self.commit("fork", "new-name", self.files)
        self.assert_stays_closed()

    def test_a_closed_change_as_one_new_commit(self):
        second = self.commit("fork", "clock", {"b.html": "b\n"})
        self.git(self.top / "github" / FORK, "update-ref", f"refs/heads/{SENT}", second)
        self.close()
        self.commit("fork", "new-name", {**self.files, "b.html": "b\n"})
        self.assert_stays_closed()

    def assert_stays_closed(self):
        for branch in ("clock", SENT):
            self.git(self.top / "github" / FORK, "update-ref", "-d", f"refs/heads/{branch}")
        (self.folder / "journal.json").unlink()
        self.forget_deploys()
        self.checks(self.head("new-name"), GREEN)
        self.at_home(self.head("new-name"), 25)
        self.assert_told(self.run_once(), TURNED_DOWN)
        self.assertEqual((len(self.pulls()), self.run_once()), (1, ""))

    def test_another_change_after_a_closed_one(self):
        self.close()
        self.commit_as("feat: a bell", "bell", {"bell.html": "ring\n"})
        self.forget_deploys()
        self.checks(self.head("bell"), GREEN)
        self.at_home(self.head("bell"), 25)
        self.assert_told(self.run_once(), report.OPENED)

    def test_the_title_names_what_is_new(self):
        self.accept()
        self.run_once()
        with self.subTest("the merged change itself, under another name"):
            self.git(self.top / "github" / FORK, "branch", "again", self.first)
            self.run_once()
            self.assertEqual(len(self.pulls()), 1)
        self.message = "feat: a bell"
        bell = self.commit_on(self.first, "fork", "bell", {"bell.html": "ring\n"})
        self.checks(bell, GREEN)
        self.forget_deploys()
        self.at_home(bell, 25)
        self.run_once()
        pull = self.pulls()[-1]
        self.assertEqual((len(self.pulls()), pull["title"]), (2, "feat: a bell"))
        self.assertNotIn("a clock on the page", pull["body"])


class Capitals(Bench):
    def test_an_account_in_other_capitals_is_the_same(self):
        self.ready(25)
        self.write("settings.toml", (self.folder / "settings.toml").read_text(encoding="utf-8").replace("wallededomo", "WalleDeDomo"))
        text = (self.folder / "walle.yml").read_text(encoding="utf-8")
        self.write("walle.yml", text.replace(f"{SITE}{FORK}", "https://GitHub.com/WALLEDEDOMO/I8-role-noticeboard"))
        self.assert_told(self.run_once(), report.OPENED)
        self.assertEqual((self.run_once(), len(self.pulls())), ("", 1))
        self.accept()
        self.release("v1.1.0")
        self.assert_told(self.run_once(), report.BACK, report.DELETED)
        self.assertIn(f'url: "{SITE}{ORIGINAL}"', (self.folder / "walle.yml").read_text(encoding="utf-8"))
