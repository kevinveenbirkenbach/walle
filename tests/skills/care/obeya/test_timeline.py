import unittest

from . import _support as bench
from ._support import HOUR, NOW, VIEW, Bench, forecast, iso, records, timeline


def done(finished, submitted, pictures):
    return forecast.Done(finished, submitted, pictures)


def entry(early, late, expires):
    times = {"earliest": early, "latest": late, "expires_at": expires}
    kept = {key: iso(value) if value else None for key, value in times.items()}
    return {"step": "sound", "label": "Ton", "set_at": iso(NOW - HOUR), "source": "chat", "waits_for": "", **kept}


class StationTest(unittest.TestCase):
    def test_parallel_orders_share_one_clock(self):
        jobs = [done(1010, 0, 1000), done(1000, 0, 1000)]
        self.assertEqual([2000 / 1010], forecast.station_rates(jobs, 100, 12, 0))

    def test_chained_overlaps_and_small_jobs_count_once(self):
        jobs = [done(10, 0, 60), done(15, 9, 10), done(20, 14, 50), done(30, 20, 100)]
        self.assertEqual([6.0, 10.0], forecast.station_rates(jobs, 100, 12, 0))
        self.assertEqual([10.0], forecast.station_rates(jobs, 100, 1, 0))

    def test_drop_the_whole_period_across_the_switch(self):
        jobs = [done(5, 0, 100), done(15, 7, 100), done(17, 12, 100), done(30, 20, 100)]
        self.assertEqual([10.0], forecast.station_rates(jobs, 100, 12, 10))


class RateTest(unittest.TestCase):
    def test_waiting_in_the_queue_is_not_drawing(self):
        jobs = [done(1000, 0, 1000), done(2000, 0, 2000)]
        self.assertEqual([1.0, 2.0], forecast.rates(jobs, 100, 12))

    def test_a_single_picture_does_not_count_but_ends_the_wait(self):
        jobs = [done(1000, 0, 1000), done(1900, 0, 1), done(2000, 0, 300)]
        self.assertEqual([1.0, 3.0], forecast.rates(jobs, 100, 12))

    def test_one_stuck_job_does_not_move_the_range(self):
        slow, fast = forecast.speed([4.0, 4.0, 4.0, 4.0, 0.01])
        self.assertEqual((4.0, 4.0), (slow, fast))

    def test_two_measurements_are_no_forecast(self):
        self.assertIsNone(forecast.speed([1.0, 2.0]))

    def test_range_runs_from_first_in_line_to_last_in_line(self):
        self.assertEqual((50.0, 200.0), forecast.window(0, 100, 200, (1.0, 2.0)))


class ExpiryTest(Bench):
    def test_estimate_shows_its_range(self):
        row = records.estimate(entry(NOW + HOUR, NOW + 2 * HOUR, NOW + 2 * HOUR), NOW)
        self.assertEqual((timeline.FORECAST, (NOW + HOUR, NOW + 2 * HOUR)), (row.state, row.span))

    def test_expired_estimate_is_open(self):
        for times in ((NOW + HOUR, NOW + 2 * HOUR, NOW - 1), (NOW - 2 * HOUR, NOW - 1, NOW + HOUR)):
            row = records.estimate(entry(*times), NOW)
            self.assertEqual((timeline.OPEN, None), (row.state, row.span))

    def test_missing_estimate_is_open(self):
        for kept in ([], [entry(None, None, None)], [entry(NOW, NOW + HOUR, None)]):
            self.write("milestones.json", kept)
            rows = records.steps(self.settings["steps"], VIEW)
            self.assertEqual([timeline.OPEN], [row.state for row in rows])

    def test_a_receipt_beats_the_estimate(self):
        self.write("milestones.json", [entry(NOW + HOUR, NOW + 2 * HOUR, NOW + 2 * HOUR)])
        self.write("state.json", {"sound": True})
        self.write("receipts/sound.json", {})
        rows = records.steps(self.settings["steps"], VIEW)
        self.assertEqual([timeline.DONE], [row.state for row in rows])

    def test_a_receipt_counts_before_the_state_knows_it(self):
        self.write("milestones.json", [entry(NOW - 2 * HOUR, NOW - 1, NOW - 1)])
        self.write("receipts/sound.json", {})
        rows = records.steps(self.settings["steps"], VIEW)
        self.assertEqual([timeline.DONE], [row.state for row in rows])

    def test_forecast_that_ran_out_is_open(self):
        state, _, span = records.expected("ordered", NOW - 5 * HOUR, (100, 100), (1.0, 1.0), VIEW)
        self.assertEqual((timeline.OPEN, None), (state, span))

    def test_a_job_with_a_result_is_no_longer_open(self):
        before = records.station(self.settings["station"], VIEW)
        self.result("order-3000", NOW - HOUR / 2)
        after = records.station(self.settings["station"], VIEW)
        self.assertEqual(["Station fertig", "Station weitere, 3.000 Bilder"], [row.label for row in before])
        self.assertEqual(["Station fertig"], [row.label for row in after])

    def test_unreadable_queue_says_so(self):
        (self.top / "queue.json").write_text("{", encoding="utf-8")
        rows = records.readable(records.station, self.settings["station"], VIEW)
        self.assertEqual([("Station", "nicht lesbar")], [(row.label, row.text) for row in rows])


class PictureTest(Bench):
    def test_same_quarter_of_an_hour_gives_the_same_bytes(self):
        first = bench.build.pictures(self.settings, NOW)
        self.assertEqual(first, bench.build.pictures(self.settings, NOW + 7 * 60))
        self.assertNotEqual(first["timeline"], bench.build.pictures(self.settings, NOW + 15 * 60)["timeline"])
