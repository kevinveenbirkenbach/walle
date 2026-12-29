import json
from datetime import UTC, datetime, timedelta

from walle_upstream import report, rules

from .stubs._bench import FORK, GREEN, ORIGINAL, ROLE, SENT, SITE, Bench

CUT = "error connecting to api.github.com\ncheck your internet connection or https://githubstatus.com"
LIMIT = "gh: API rate limit exceeded for user ID 1. (HTTP 403)"


class WholeWay(Bench):
    def setUp(self):
        super().setUp()
        self.now = datetime.now(UTC)
        self.store(clock=self.stamp(0))

    def walk(self):
        self.ready(23)
        self.assertEqual(self.program("run").stdout, "")
        self.assertEqual(self.pulls(), [])
        self.forget_deploys()
        self.deployed(self.head("clock"), 25)

    def test_one_change_goes_the_whole_way(self):
        self.walk()
        self.assertIn(f"{SITE}{ORIGINAL}/pull/1", self.program("run").stdout)
        second = self.commit_as("fix: the clock was late", "clock", {"clock.html": "tock\n"})
        self.checks(second, GREEN)
        self.at_home(second, 25)
        self.assertEqual(self.program("run").stdout, "")
        self.assertIn(second, self.pulls()[0]["body"])
        self.accept()
        self.program("run")
        self.assertIn("clock", self.branches())
        self.release("v1.1.0")
        text = self.program("run").stdout
        self.assertIn("v1.1.0", text)
        self.assertNotIn("clock", self.branches())
        inventory = (self.folder / "walle.yml").read_text(encoding="utf-8")
        self.assertIn(f'url: "{SITE}{ORIGINAL}"\n      version: "v1.1.0"  # runs at home', inventory)
        self.assertEqual(len(self.pulls()), 1)

    def test_the_journey_from_one_midnight_to_the_release(self):
        self.now = self.now.replace(hour=23, minute=58) - timedelta(days=1)
        for number in range(5):
            self.role, self.fork = f"web-app-{number}", f"wallededomo/web-app-{number}"
            self.make_pair(f"infinito-nexus/web-app-{number}", self.fork)
            self.ready(25)
        self.role, self.fork = ROLE, FORK
        first = self.commit("fork", "clock", self.files)
        self.checks(first, GREEN)
        self.sources[ROLE] = (FORK, first)
        self.at_home(first, 24.5)
        self.store(minutes=1, clock=self.stamp(0))
        self.assertEqual(self.program("run").stdout.count("/pull/"), 5)
        self.assertEqual({pull["at"] for pull in self.store()["pulls"]}, {f"infinito-nexus/web-app-{number}" for number in range(5)})

        self.store(clock=self.stamp(-24))
        later = self.unpushed("clock", {"clock.html": "Rumpelstilz\n"})
        self.meanwhile("--method POST", self.pushing(later, "clock"))
        self.assert_told(self.program("run").stdout, report.OPENED)
        self.assert_happened()
        self.assertEqual((self.head(SENT), self.head("clock")), (first, later))
        self.assert_told(self.program("run").stdout, report.UNFIT[rules.PRIVATE])
        self.assertEqual(self.head(SENT), first)

        self.close()
        self.assert_told(self.program("run").stdout, report.CLOSED)
        self.git(self.top / "github" / FORK, "branch", "new-name", first)
        self.assert_told(self.program("run").stdout, report.UNFIT[rules.TURNED_DOWN])
        self.assertEqual((self.program("run").stdout, len(self.pulls())), ("", 1))

        self.message = "feat: a bell"
        bell = self.commit("fork", "bell", {"bell.html": "ring\n"})
        self.checks(bell, GREEN)
        self.at_home(bell, -25)
        self.store(clock=self.stamp(-50))
        self.assert_told(self.program("run").stdout, report.OPENED)
        self.accept()
        self.release("v1.1.0")
        self.assert_told(self.program("run").stdout, report.BACK, report.DELETED)
        self.assertEqual([name for name in self.branches() if "bell" in name], [])
        self.assertEqual(self.program("run").stdout, "")

    def test_a_killed_program_is_finished_by_the_next_run(self):
        self.walk()
        calls = 0
        while not self.pulls():
            calls += 1
            self.store(calls=[], trouble={"at": calls, "text": ""})
            self.assertEqual(self.program("run").returncode, -9)
        self.assertGreater(calls, 3)
        self.assertIn("/pull/1", self.program("run").stdout)
        self.assertEqual(self.program("run").stdout, "")
        self.assertEqual(len(self.pulls()), 1)

    def finish_after(self, text):
        self.walk()
        self.commit("original", "main", {"news.md": "news\n"})
        at, seen = 1, []
        while True:
            self.store(calls=[], trouble={"at": at, "text": text})
            done = self.program("run")
            self.assertEqual((done.returncode, done.stderr), (0, ""))
            seen.append(done.stdout)
            if self.store()["trouble"]:
                break
            at += 1
        self.store(trouble=None)
        self.program("run")
        self.assertGreater(at, 5)
        self.assertEqual(len(self.pulls()), 1)
        self.assertEqual(len(self.pulls_at(FORK)), 1)
        self.assertEqual("".join(seen).count(f"{ORIGINAL}/pull/"), 1)
        return seen

    def test_a_cut_connection_at_every_question(self):
        self.assert_told(self.finish_after(CUT)[0], report.CUT_OFF)

    def test_too_many_requests_at_every_question(self):
        seen = self.finish_after(LIMIT)
        self.assert_told(seen[0], report.LIMITED)
        self.assert_not_told(seen[1], report.LIMITED)

    def test_the_state_line(self):
        self.walk()
        self.program("run")
        state = json.loads(self.program("state").stdout)
        self.assertEqual((state["forks"], state["ahead"], state["behind"]), (1, 1, 0))
        self.assertEqual(state["waiting"], [f"{SITE}{ORIGINAL}/pull/1"])
