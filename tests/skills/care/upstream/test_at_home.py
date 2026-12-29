import json
import signal

from walle_upstream import report

from .stubs._bench import FORK, ROLE, Bench


class Notes(Bench):
    def rows(self, *what):
        path = self.folder / "deploys.jsonl"
        lines = path.read_text(encoding="utf-8").splitlines() if path.exists() else []
        return [row for row in map(json.loads, lines) if row["what"] in what]

    def test_a_deploy_notes_its_start_and_its_end(self):
        head = self.ready(25)
        self.forget_deploys()
        seen = f"grep -c start '{self.folder / 'deploys.jsonl'}'; ! grep -q end '{self.folder / 'deploys.jsonl'}'"
        self.assertEqual(self.program("deploy", "all", "--", "sh", "-c", seen).returncode, 0)
        [start, end] = self.rows("start", "end")
        self.assertEqual((start["what"], end["what"], end["green"]), ("start", "end", True))
        self.assertEqual((end["role"], end["fork"], end["commit"], end["deploy"]), (ROLE, FORK, head, start["deploy"]))

    def test_a_deploy_notes_only_what_it_names(self):
        self.ready(25)
        self.role, self.fork = "web-app-other", "wallededomo/other"
        self.at_home("a" * 40, 25)
        self.forget_deploys()
        self.assertEqual(self.program("deploy", "web-app-other", "true").returncode, 0)
        self.assertEqual({row["role"] for row in self.rows("start", "end")}, {"web-app-other"})
        self.assertEqual(self.program("deploy", "web-app-typo", "true").returncode, 2)

    def test_a_role_that_was_away_starts_its_day_again(self):
        head = self.ready(60)
        text = (self.folder / "walle.yml").read_text(encoding="utf-8")
        self.write("walle.yml", "users: {}\n")
        self.program("deploy", "all", "true")
        self.write("walle.yml", text)
        self.program("deploy", "all", "true")
        self.assertEqual([row["commit"] for row in self.rows("end")], [head, "", head])
        self.store(clock=self.stamp(-12))
        self.assertEqual((self.program("run").stdout, self.pulls()), ("", []))

    def test_notes_are_for_the_owner_of_the_folder_only(self):
        self.ready(25)
        self.forget_deploys()
        self.program("fault", ROLE)
        self.program("run")
        for name in ("deploys.jsonl", "journal.json", "state.json"):
            self.assertEqual((self.folder / name).stat().st_mode & 0o077, 0)

    def test_make_passes_the_deploy_and_its_exit_code_on(self):
        self.ready(25)
        self.forget_deploys()
        self.assertEqual(self.make("upstream-deploy", "ROLE=all", "COMMAND=exit 3").returncode, 2)
        self.assertEqual(self.make("upstream-deploy", "ROLE=all", "COMMAND=test 'a b' = \"a b\"").returncode, 0)
        self.assertEqual([row["green"] for row in self.rows("end")], [False, True])

    def test_make_with_and_without_dry(self):
        self.ready(60)
        for word in ("1", "yes", "true"):
            self.assertIn("Probelauf", self.make("upstream", f"DRY={word}").stdout)
        self.assertEqual(self.pulls(), [])
        self.assertIn("/pull/1", self.make("upstream").stdout)
        self.assertIn("/pull/1", self.make("upstream-state").stdout)

    def test_a_fault_needs_a_role_of_the_inventory(self):
        self.ready(25)
        self.assertEqual(self.program("fault", ROLE).returncode, 0)
        self.assertEqual(self.program("fault", "web-app-typo").returncode, 2)
        self.assertEqual(len(self.rows("fault")), 1)


class Day(Bench):
    def words(self, name):
        return {"fork": FORK, "commit": self.head("clock"), "deploy": name}

    def assert_waits(self, hours):
        """
        Args:
            hours: After how many hours it still waits. One day after a run saw the list, it goes.
        """
        self.run_once()
        self.run_later(hours)
        self.assertEqual(self.pulls(), [])
        self.run_later(hours + 25)
        self.assertEqual(len(self.pulls()), 1)

    def test_a_red_deploy_starts_the_day_again(self):
        self.ready(60)
        self.note(3, "start", **self.words("red"))
        self.note(2, "end", green=False, **self.words("red"))
        self.assertEqual((self.run_later(21), self.pulls()), ("", []))
        self.run_later(22)
        self.assertEqual(len(self.pulls()), 1)

    def test_a_deploy_that_never_ended_is_a_fault(self):
        self.ready(60)
        self.note(30, "start", **self.words("killed"))
        self.assert_waits(23)

    def test_a_deploy_that_is_killed(self):
        self.ready(60)
        self.assertEqual(self.program("deploy", "all", "--", "sh", "-c", "kill -KILL $PPID").returncode, -signal.SIGKILL)
        self.store(clock=self.stamp(0))
        self.assertEqual((self.run_later(12), self.pulls()), ("", []))

    def test_a_deploy_of_the_same_commit_changes_nothing(self):
        self.ready(60)
        self.deployed(self.head("clock"), 1)
        self.assert_told(self.run_once(), report.OPENED)

    def test_a_fault_while_the_clock_stood_back(self):
        self.ready(30)
        self.fault(50)
        self.assert_waits(23)

    def test_a_line_from_the_future_says_nothing(self):
        self.ready(60)
        self.fault(-100)
        self.assert_waits(23)

    def test_a_clock_that_stood_back_is_known_by_the_next_line(self):
        self.ready(60)
        self.fault(70)
        self.deployed(self.head("clock"), 25)
        self.assert_told(self.run_once(), report.OPENED)

    def test_a_damaged_line_is_told_and_counts_as_a_fault_of_every_role(self):
        for damage in (b'{"role": "web-a', b"\0" * 40, b"J\xf6rg", b'{"what": "end"}', b"[]", b'{"what": "fault", "role": "x", "time": 5}'):
            with self.subTest(damage=damage):
                self.setUp()
                self.ready(60)
                with (self.folder / "deploys.jsonl").open("ab") as file:
                    file.write(damage)
                text = self.run_once()
                self.assert_told(text, report.TORN)
                self.assertIn(str(self.folder / "deploys.jsonl"), text)
                self.assertEqual(self.run_later(12), "")
                self.assertEqual(self.pulls(), [])
                self.assert_told(self.run_later(25), report.OPENED)

    def test_an_empty_list_is_told(self):
        self.ready(60)
        self.write("deploys.jsonl", "")
        self.assert_told(self.run_once(), report.TORN)
        self.assertEqual((self.run_once(), self.pulls()), ("", []))

    def test_a_deploy_goes_on_when_the_list_is_damaged(self):
        self.ready(60)
        self.write("deploys.jsonl", "\0\0\0")
        self.assertEqual(self.program("deploy", "all", "true").returncode, 0)


class DuringTheRun(Bench):
    def setUp(self):
        super().setUp()
        self.head_at_home = self.ready(60)

    def line(self, what, **words):
        row = {"what": what, "role": ROLE, "time": self.stamp(0), **words}
        return ("sh", "-c", f"echo '{json.dumps(row)}' >> '{self.folder / 'deploys.jsonl'}'")

    def test_a_fault_right_before_the_opening_counts(self):
        for at in ("/status?", " ls-remote "):
            with self.subTest(at=at):
                self.setUp()
                self.meanwhile(at, self.line("fault"))
                self.assertEqual((self.run_once(), self.pulls()), ("", []))
                self.assert_happened()

    def test_a_deploy_of_something_else_that_ends_changes_nothing(self):
        words = {"fork": FORK, "commit": self.head("main"), "deploy": "other"}
        self.meanwhile("/status?", self.line("start", **words), self.line("end", green=True, **words))
        self.assert_told(self.run_once(), report.OPENED)
        self.assert_happened()

    def test_a_deploy_that_was_running_and_ends_changes_nothing(self):
        words = {"fork": FORK, "commit": self.head_at_home, "deploy": "running"}
        self.note(1, "start", **words)
        self.meanwhile("repos/", self.line("end", green=True, **words))
        self.assertEqual((self.run_once(), self.pulls()), ("", []))
        self.assert_happened()
        self.assert_told(self.run_once(), report.OPENED)

    def test_the_day_is_measured_by_the_clock_of_github(self):
        self.assertEqual((self.run_later(-37), self.pulls()), ("", []))
        self.assert_told(self.run_later(-36), report.OPENED)


class Records(Bench):
    def test_a_broken_record_gives_one_sentence_that_names_the_file(self):
        self.ready(25)
        self.run_once()
        kept = (self.folder / "journal.json").read_bytes()
        cases = [("run", "journal.json", kept), ("state", "state.json", (self.folder / "state.json").read_bytes())]
        cases += [("run", name, (self.folder / name).read_bytes()) for name in ("settings.toml", "walle.yml")]
        for command, name, good in cases:
            for broken in (b"", b"\0" * len(good), good[: len(good) // 2] if name.endswith("json") else b"\xff"):
                with self.subTest(name=name, broken=broken[:10]):
                    (self.folder / name).write_bytes(broken)
                    done = self.program(command)
                    self.assertEqual((done.returncode, done.stdout, len(done.stderr.splitlines())), (2, "", 1))
                    self.assertIn(str(self.folder / name), done.stderr)
            (self.folder / name).write_bytes(good)
        self.assertEqual(self.program("run").stdout, "")

    def test_a_record_of_something_else(self):
        for text in ("[]", "{}", '"x"', "7"):
            with self.subTest(text=text):
                self.write("journal.json", text)
                done = self.program("run")
                self.assertEqual((done.returncode, len(done.stderr.splitlines())), (2, 1))
