from urllib.error import URLError

from ._support import HOUR, JOB, NETWORK_ERROR, NOW, QUIET, SCAN, SCRIPT_ERROR, Bench


class RepeatTest(Bench):
    def told(self):
        self.run_at(NOW - 60, SCRIPT_ERROR)
        return self.only(self.scan(NOW))["id"]

    def test_the_same_failure_is_told_once_also_after_a_restart(self):
        self.told()
        (self.state / "state.new").write_text("{", encoding="utf-8")
        self.assertEqual(self.scan(NOW + SCAN), QUIET)

    def test_without_an_answer_it_wakes_three_times_and_then_never_again(self):
        self.told()
        calls = [self.scan(NOW + turn * 6 * HOUR) for turn in range(1, 5)]
        self.assertEqual([call["wakeAgent"] for call in calls], [True, True, False, False])
        self.assertEqual([call["incidents"][0]["last_call"] for call in calls[:2]], [False, True])

    def called_three_times(self):
        name = self.told()
        for turn in range(1, 3):
            self.assertEqual(self.only(self.scan(NOW + turn * 6 * HOUR))["id"], name)
        return name

    def test_a_failure_after_a_clean_run_wakes_again_although_no_call_got_an_answer(self):
        name = self.called_three_times()
        self.run_at(NOW + 19 * HOUR, None)
        self.assertEqual(self.scan(NOW + 21 * HOUR), QUIET)
        self.assertEqual(self.main(NOW + 21 * HOUR, "look")["incidents"], [])
        self.run_at(NOW + 43 * HOUR, SCRIPT_ERROR)
        again = self.only(self.scan(NOW + 45 * HOUR))
        self.assertEqual((again["id"], again["runs"], again["last_call"]), (name, 1, False))

    def test_a_clean_run_and_a_new_failure_between_two_scans_wake_again_too(self):
        self.called_three_times()
        self.run_at(NOW + 19 * HOUR, None)
        self.run_at(NOW + 43 * HOUR, SCRIPT_ERROR)
        self.assertEqual(self.only(self.scan(NOW + 45 * HOUR))["runs"], 1)

    def relapsed(self):
        name = self.called_three_times()
        self.run_at(NOW + 12.5 * HOUR, None)
        self.run_at(NOW + 14 * HOUR, SCRIPT_ERROR)
        self.assertEqual(self.scan(NOW + 15 * HOUR), QUIET)
        return name

    def test_a_job_that_breaks_again_right_after_the_last_call_wakes_a_day_later(self):
        name = self.relapsed()
        self.assertEqual(self.scan(NOW + 19 * HOUR), QUIET)
        again = self.only(self.scan(NOW + 37 * HOUR))
        self.assertEqual((again["id"], again["runs"], again["last_call"]), (name, 2, False))

    def test_an_answer_to_the_last_call_is_taken_although_the_job_broke_again(self):
        name = self.relapsed()
        self.assertEqual(self.main(NOW + 16 * HOUR, "close", name, "handed_over"), {"id": name, "status": "handed_over"})
        self.assertEqual(self.scan(NOW + 60 * HOUR), QUIET)

    def test_a_job_that_broke_again_and_healed_stays_quiet(self):
        self.relapsed()
        self.run_at(NOW + 17 * HOUR, None)
        self.assertEqual(self.scan(NOW + 19 * HOUR), QUIET)
        self.assertEqual(self.main(NOW + 19 * HOUR, "look")["incidents"], [])

    def test_a_late_answer_to_the_last_call_is_taken_although_a_run_was_clean(self):
        name = self.called_three_times()
        self.run_at(NOW + 13 * HOUR, None)
        self.assertEqual(self.scan(NOW + 15 * HOUR), QUIET)
        self.assertEqual(self.main(NOW + 15 * HOUR, "close", name, "handed_over"), {"id": name, "status": "handed_over"})

    def test_a_fixed_one_needs_a_clean_run_to_be_over(self):
        name = self.told()
        self.assertEqual(self.main(NOW, "close", name, "fixed"), {"id": name, "status": "fixed"})
        self.assertEqual(len(self.main(NOW, "look")["incidents"]), 1)
        self.run_at(NOW + 60, None)
        self.assertEqual(self.scan(NOW + SCAN), QUIET)
        self.assertEqual(self.main(NOW + SCAN, "look")["incidents"], [])

    def test_a_new_failure_after_fixed_wakes_again_after_a_day(self):
        name = self.told()
        self.main(NOW, "close", name, "fixed")
        self.run_at(NOW + 60, SCRIPT_ERROR)
        self.assertEqual(self.scan(NOW + SCAN), QUIET)
        self.assertEqual(self.only(self.scan(NOW + 25 * HOUR))["runs"], 2)

    def test_what_the_operator_has_stays_quiet(self):
        self.main(NOW, "close", self.told(), "handed_over")
        self.run_at(NOW + 60, SCRIPT_ERROR)
        self.assertEqual(self.scan(NOW + 25 * HOUR), QUIET)

    def test_only_a_reported_incident_can_be_closed(self):
        name = self.told()
        for words in (("close", "unknown", "fixed"), ("close", name, "ignored"), ("rerun", JOB)):
            with self.assertRaises(SystemExit):
                self.main(NOW, *words)

    def test_a_network_problem_that_heals_costs_no_token(self):
        self.run_at(NOW - 60, NETWORK_ERROR)
        self.assertEqual(self.scan(NOW), QUIET)
        self.run_at(NOW + 60, None)
        self.assertEqual(self.scan(NOW + SCAN), QUIET)
        self.assertEqual(self.main(NOW + SCAN, "look")["incidents"], [])

    def test_a_network_problem_that_stays_wakes_at_the_third_scan(self):
        self.web.side_effect = URLError("Zebrastein")
        self.run_at(NOW - 60, NETWORK_ERROR)
        self.assertEqual([self.scan(NOW), self.scan(NOW + SCAN)], [QUIET, QUIET])
        report = self.scan(NOW + 2 * SCAN)
        self.assertEqual(self.only(report)["kind"], "network")
        self.assertEqual(report["unreachable"], ["cloud", "github", "microblog", "video"])

    def test_a_job_that_fails_again_while_the_network_works_wakes_early(self):
        self.run_at(NOW - 60, NETWORK_ERROR)
        self.scan(NOW)
        self.run_at(NOW + 60, NETWORK_ERROR)
        self.assertEqual(self.only(self.scan(NOW + SCAN))["runs"], 2)

    def test_a_job_that_heals_and_breaks_all_day_wakes(self):
        reports = []
        for turn in range(3):
            start = NOW + turn * 2 * SCAN
            self.run_at(start - 60, NETWORK_ERROR)
            reports.append(self.scan(start))
            self.run_at(start + 60, None)
            self.scan(start + SCAN)
        self.assertEqual([report["wakeAgent"] for report in reports], [False, False, True])

    def test_only_public_pages_are_asked_again_and_three_times_at_most(self):
        self.web.side_effect = URLError("Zebrastein")
        self.run_at(NOW - 60, NETWORK_ERROR)
        self.scan(NOW)
        asked = [call.args[0] for call in self.web.call_args_list]
        self.assertEqual(len(asked), 4 * 3)
        self.assertEqual({request.get_method() for request in asked}, {"GET"})
        self.assertFalse(any(request.has_header("Authorization") for request in asked))
