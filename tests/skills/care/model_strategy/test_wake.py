import json

from ._support import DAY, LARGE, NOW, QUIET, Bench


class WakeTest(Bench):
    def dear(self):
        self.call(60, "run", LARGE, "in=150000 out=20000 total=1 latency=2.0s")

    def test_a_quiet_day_wakes_nobody_and_is_noted(self):
        self.assertEqual(self.main("run", NOW), QUIET)
        lines = (self.home / "history.jsonl").read_text(encoding="utf-8").splitlines()
        self.assertEqual([json.loads(line)["found"] for line in lines], [{}])

    def test_the_same_finding_wakes_once_a_week(self):
        self.dear()
        self.assertEqual(list(self.main("run", NOW)["new"]), ["job:Water the plants"])
        self.assertEqual(self.main("run", NOW + 60), QUIET)
        told = {"told": {"job:Water the plants": NOW - 7 * DAY}}
        (self.home / "state.json").write_text(json.dumps(told), encoding="utf-8")
        self.assertIn("job:Water the plants", self.main("run", NOW)["new"])

    def test_a_damaged_state_only_tells_again(self):
        self.dear()
        for text in ("{", "[]", '{"told": {"job:Water the plants": "soon"}}'):
            (self.home / "state.json").write_text(text, encoding="utf-8")
            self.assertIn("job:Water the plants", self.main("run", NOW)["new"])

    def test_a_look_writes_nothing(self):
        self.dear()
        self.day()
        self.assertEqual([path.name for path in self.home.iterdir()], ["chat.toml"])

    def test_without_the_private_file_it_says_what_to_do(self):
        (self.home / "chat.toml").unlink()
        with self.assertRaises(SystemExit) as stopped:
            self.main("run", NOW)
        self.assertIn("chat.toml", str(stopped.exception))
