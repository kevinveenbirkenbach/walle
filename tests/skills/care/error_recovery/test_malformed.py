import fcntl
import json

from ._support import HOUR, JOB, NOW, QUIET, SCRIPT_ERROR, Bench, agent_text


class MalformedTest(Bench):
    def test_a_broken_source_is_a_failure_of_the_scanner(self):
        self.run_at(NOW - 60, SCRIPT_ERROR)
        self.scan(NOW - 30)
        (self.cron / "jobs.json").write_text("{", encoding="utf-8")
        report = self.scan(NOW)
        self.assertEqual(report["broken_sources"], ["jobs"])
        self.assertEqual((self.only(report)["job"], self.only(report)["kind"]), ("scanner", "source"))

    def test_a_broken_record_hides_no_other_record(self):
        self.jobs["broken"] = "no record"
        self.job(JOB)
        self.run_at(NOW - 120, SCRIPT_ERROR, job="../../etc")
        self.run_at(NOW - 60, SCRIPT_ERROR)
        report = self.scan(NOW)
        self.assertEqual({found["job"] for found in report["incidents"]}, {JOB, "scanner"})
        self.assertEqual(report["unread_records"], 2)

    def test_an_archive_that_is_cut_off_is_no_success(self):
        self.archive(NOW - 60, agent_text("Do it.", "All is well.")[:-4])
        self.archive(NOW - 90, "Zebrastein")
        report = self.scan(NOW)
        self.assertEqual((self.only(report)["job"], report["unread_records"]), ("scanner", 2))

    def test_a_damaged_state_is_kept_aside_and_told(self):
        self.state.mkdir()
        for text in ("{", json.dumps({"scanned": 0, "seen": {}, "cases": {"a": {}}})):
            (self.state / "state.json").write_text(text, encoding="utf-8")
            self.assertEqual(self.scan(NOW)["broken_sources"], ["state"])
            self.assertEqual((self.state / "state.damaged").read_text(encoding="utf-8"), text)
        self.assertEqual(self.scan(NOW + 60), QUIET)

    def test_a_long_pause_leaves_no_gap(self):
        self.assertEqual(self.scan(NOW), QUIET)
        self.run_at(NOW + HOUR, SCRIPT_ERROR)
        self.assertEqual(self.only(self.scan(NOW + 100 * HOUR))["kind"], "run")

    def test_a_second_scan_at_the_same_time_does_nothing(self):
        self.run_at(NOW - 60, SCRIPT_ERROR)
        self.state.mkdir()
        with (self.state / "lock").open("w") as lock:
            fcntl.flock(lock, fcntl.LOCK_EX)
            self.assertEqual(self.scan(NOW), QUIET)
        self.assertFalse((self.state / "state.json").exists())

    def test_a_look_changes_nothing(self):
        self.run_at(NOW - 60, SCRIPT_ERROR)
        self.assertEqual(len(self.main(NOW, "look")["incidents"]), 1)
        self.assertFalse(self.state.exists())
