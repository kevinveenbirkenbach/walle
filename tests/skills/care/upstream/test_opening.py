from walle_upstream import report, rules

from .stubs._bench import (
    FORK,
    GREEN,
    ORIGINAL,
    RED,
    RUNNING,
    SENT,
    SENTENCE,
    SITE,
    Bench,
    ran,
)

MESSAGE = """feat: a clock on the page

You see what time it is, @everyone.

Tested: a phone and a wall screen
Measured: 12 ms instead of 80 ms
Signed-off-by: walle <walle@example.org>"""


class Opening(Bench):
    def assert_closed(self, words=""):
        text = self.run_once()
        self.assertEqual(self.pulls(), [])
        if words:
            self.assert_told(text, words)
        else:
            self.assertEqual(text, "")

    def test_every_rule_kept(self):
        self.message = MESSAGE
        head = self.ready(24)
        self.assert_told(self.run_once(), report.OPENED)
        [pull] = self.pulls()
        self.assertEqual((pull["title"], pull["base"], pull["sha"]), ("feat: a clock on the page", "main", head))
        for words in (
            "You see what time it is, @\u200beveryone.",
            f"green on commit {head}",
            "- a phone and a wall screen",
            "## Measured\n\n- 12 ms instead of 80 ms",
            SENTENCE,
        ):
            self.assertIn(words, pull["body"])
        self.assertNotIn("Signed-off-by", pull["body"])

    def test_a_minute_too_early(self):
        self.ready(24 - 1 / 60)
        self.assert_closed()

    def test_a_change_that_is_not_at_home(self):
        self.ready(25)
        self.at_home(self.head("main"), 0)
        self.assert_closed()

    def test_a_gap_at_home_starts_the_day_again(self):
        head = self.ready(60)
        self.deployed(self.head("main"), 30)
        self.deployed(head, 5)
        self.assert_closed()

    def test_an_inventory_nobody_deployed(self):
        self.ready(25)
        self.forget_deploys()
        self.assert_closed()

    def test_a_deploy_of_another_repository(self):
        head = self.ready(25)
        self.forget_deploys()
        self.fork = ORIGINAL
        self.deployed(head, 30)
        self.assert_closed()

    def test_a_fault_starts_the_day_again(self):
        self.ready(60)
        self.fault(23)
        self.assert_closed()

    def test_an_old_fault_and_one_of_another_role(self):
        self.ready(60)
        self.fault(24)
        self.role = "web-app-pulse"
        self.fault(1)
        self.assert_told(self.run_once(), report.OPENED)

    def test_checks_that_are_not_green(self):
        head = self.ready(25)
        for rows, words in ((RUNNING, ""), (RED, report.UNFIT[rules.FAILED]), ([], report.UNFIT[rules.UNCHECKED])):
            with self.subTest(words=words):
                self.checks(head, rows)
                self.assert_closed(words)

    def test_green_on_an_older_commit_only(self):
        self.ready(25)
        newest = self.commit("fork", "clock", {"clock.html": "tock\n"})
        self.at_home(newest, 25)
        self.assert_closed(report.UNFIT[rules.UNCHECKED])

    def test_a_tag_at_home_is_no_commit(self):
        head = self.ready(25)
        self.git(self.top / "github" / FORK, "tag", "v1", head)
        self.at_home("v1", 25)
        self.assert_closed(report.NO_COMMIT)

    def test_a_workflow_with_an_odd_name_or_a_new_place(self):
        workflow = {".github/workflows/prüfung.yml": "on: push\n", ".github/workflows/ci.yml": "on: push\njobs: {}\n"}
        for name, text in workflow.items():
            with self.subTest(name=name):
                self.files = {name: text}
                self.ready(25)
                self.assert_closed(report.UNFIT[rules.WORKFLOW])
                self.git(self.top / "github" / FORK, "update-ref", "-d", "refs/heads/clock")
        self.commit("original", "main", {".github/workflows/ci.yml": "on: push\njobs: {}\n"})
        self.commit_on("original/main", "fork", "clock", {"clock.html": "tick\n"})
        desk = self.top / "desk" / FORK
        self.git(desk, "mv", ".github/workflows/ci.yml", "old.yml")
        self.git(desk, "commit", "--quiet", "-m", "chore: move")
        self.git(desk, "push", "--quiet", "fork", "HEAD:refs/heads/clock")
        self.checks(self.head("clock"), GREEN)
        self.at_home(self.head("clock"), 25)
        self.assert_closed(".github/workflows/ci.yml")

    def test_a_workflow_is_reported_and_never_sent(self):
        self.files = {".github/workflows/test.yml": "on: push\n", "clock.html": "tick\n"}
        self.ready(25)
        self.assert_closed(".github/workflows/test.yml")

    def test_the_branch_home_and_an_empty_branch_are_no_change(self):
        self.checks(self.commit("fork", "home", {"clock.html": "tick\n"}), GREEN)
        self.git(self.top / "github" / FORK, "branch", "empty", "main")
        self.at_home(self.head("home"), 25)
        self.assert_closed()


class Green(Bench):
    def test_what_is_green(self):
        head = self.ready(25)
        good, foreign = ran("workflow_runs", "success"), {"kind": "statuses", "state": "success"}
        for rows in (
            [foreign],
            [ran("check_runs", "success"), foreign],
            [good, ran("workflow_runs", "startup_failure")],
            [good, ran("workflow_runs", "skipped")],
            [good, ran("workflow_runs", "neutral")],
            [good, ran("workflow_runs", "cancelled")],
            [good, ran("workflow_runs", "action_required")],
            [good, ran("check_runs", "failure")],
            [good, ran("workflow_runs", None)],
            [*GREEN, {"kind": "statuses", "state": "failure"}],
            [*GREEN, {"kind": "statuses", "state": "pending"}],
        ):
            with self.subTest(rows=rows):
                self.checks(head, rows)
                self.run_once()
                self.assertEqual((self.pulls(), SENT in self.branches()), ([], False))
        self.checks(head, [*GREEN, foreign])
        self.assert_told(self.run_once(), report.OPENED)

    def test_a_check_on_the_second_page_counts(self):
        head = self.ready(25)
        self.checks(head, [ran("workflow_runs", "success")] * 100 + [ran("workflow_runs", "failure")])
        self.assert_closed(report.UNFIT[rules.FAILED])

    def assert_closed(self, words):
        self.assert_told(self.run_once(), words)
        self.assertEqual(self.pulls(), [])


class Limits(Bench):
    def two_changes(self):
        first = self.commit_as("feat: a", "first", {"a.html": "a\n"})
        self.commit_as("feat: b", "second", {"b.html": "b\n"})
        desk = self.top / "desk" / FORK
        self.git(desk, "merge", "--quiet", "--no-edit", first)
        self.git(desk, "push", "--quiet", "fork", "HEAD:refs/heads/home")
        for branch in ("first", "second"):
            self.checks(self.head(branch), GREEN)
        self.at_home(self.head("home"), 25)

    def test_one_per_role_at_a_time(self):
        self.two_changes()
        self.run_once()
        self.assertEqual([pull["title"] for pull in self.pulls()], ["feat: a"])
        self.assertEqual(self.run_once(), "")
        self.close()
        self.run_once()
        self.assertEqual([pull["title"] for pull in self.pulls()], ["feat: a", "feat: b"])

    def many_changes(self, amount):
        roles = [f"web-app-{number}" for number in range(amount)]
        for role in roles:
            original, fork = f"infinito-nexus/{role}", f"wallededomo/{role}"
            self.make_pair(original, fork)
            self.role, self.fork = role, fork
            self.ready(25)
        return roles

    def test_five_a_day(self):
        roles = self.many_changes(6)
        self.run_once()
        self.assertEqual(len(self.store()["pulls"]), 5)
        self.assertEqual((self.run_once(), self.run_later(22)), ("", ""))
        self.assertEqual(len(self.store()["pulls"]), 5)
        self.run_later(23.9)
        self.assertEqual(sorted(pull["at"] for pull in self.store()["pulls"]), [f"infinito-nexus/{role}" for role in roles])

    def test_five_across_midnight_and_without_the_journal(self):
        self.many_changes(6)
        self.now = self.now.replace(hour=23, minute=58)
        self.store(minutes=1)
        self.run_once()
        self.assertEqual(len({pull["created_at"][:10] for pull in self.store()["pulls"]}), 2)
        self.assertEqual(len(self.store()["pulls"]), 5)
        (self.folder / "journal.json").unlink()
        self.run_later(1)
        self.assertEqual(len(self.store()["pulls"]), 5)

    def test_a_refused_change_blocks_no_other(self):
        self.two_changes()
        self.store(refuse="feat: a")
        self.assertIn("Validation Failed", self.run_once())
        self.assertEqual([pull["title"] for pull in self.pulls()], ["feat: b"])
        self.assertEqual(self.run_once(), "")

    def test_two_roles_never_share_a_fork(self):
        head = self.ready(25)
        self.role = "web-app-other"
        self.at_home(head, 25)
        self.assertIn("name the same fork", self.program("run").stderr)
        self.assertEqual(self.pulls(), [])


class Updating(Bench):
    def setUp(self):
        super().setUp()
        self.first = self.ready(25)
        self.run_once()

    def test_a_new_commit_waits_for_its_own_day(self):
        second = self.commit_as("fix: the clock was late", "clock", {"clock.html": "tock\n"})
        self.checks(second, GREEN)
        self.at_home(second, 23)
        self.assertEqual(self.run_once(), "")
        self.assertIn(self.first, self.pulls()[0]["body"])
        self.assertEqual(self.run_later(1), "")
        [pull] = self.pulls()
        self.assertIn(second, pull["body"])
        self.assertIn("**fix: the clock was late**", pull["body"])

    def test_a_workflow_in_an_open_pull_request(self):
        self.commit("fork", "clock", {".github/actions/a/action.yml": "x\n"})
        self.assert_told(self.run_once(), report.UNFIT[rules.WORKFLOW])
        self.assertEqual((self.run_once(), self.head(SENT)), ("", self.first))

    def test_a_workflow_somebody_else_pushed_into_the_pull_request(self):
        self.commit("fork", SENT, {".github/actions/a/action.yml": "x\n"})
        self.assert_told(self.run_once(), report.WORKFLOW_SENT, report.MOVED)
        self.assertEqual((self.run_once(), self.head(SENT)), ("", self.first))

    def test_a_text_somebody_else_wrote_stays(self):
        store = self.store()
        store["pulls"][0]["body"] = "my own words"
        self.store(pulls=store["pulls"])
        self.run_once()
        self.assertEqual(self.pulls()[0]["body"], "my own words")

    def test_the_link_leads_to_the_original(self):
        self.assertEqual(self.pulls()[0]["html_url"], f"{SITE}{ORIGINAL}/pull/1")
