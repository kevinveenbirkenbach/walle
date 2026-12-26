import io
from datetime import UTC, datetime, timedelta
from types import SimpleNamespace
from unittest import TestCase, mock
from zoneinfo import ZoneInfo

import walle_common
from daily_life import __main__ as program
from daily_life import weather

from ._case import ProgramCase
from .stubs import _cloud as cloud

ZONE = ZoneInfo("Europe/Berlin")
MORNING = datetime(2026, 12, 22, 7, 0, tzinfo=ZONE)
HOURS = 25
ODD_CLASSES = (
    ('CLASS;X-TAG="one","two":PRIVATE',),
    ("CLASS;X-TAG:PRIVATE",),
    ('CLASS;X-TAG="one:PRIVATE',),
    ("CLASS :PRIVATE",),
    ("CLASS",),
    ("CLASS:",),
    ("CLASS:PUBLIC", "CLASS:PRIVATE"),
    ("class:private",),
    ("BEGIN:VALARM", "TRIGGER:-PT5M", "CLASS:PRIVATE"),
    ("END:VALARM", "CLASS:PRIVATE"),
    ("BEGIN:VALARM", "END:VTODO", "CLASS:PRIVATE"),
    ("\ufeffCLASS:PRIVATE",),
    ("item1.CLASS:PRIVATE",),
    ("CLASS=PRIVATE",),
)


def forecast(rain_hours, chance):
    wet = [hour in rain_hours for hour in range(HOURS)]
    return {
        "hourly": {
            "time": [f"2026-12-22T{hour:02}:00" for hour in range(24)] + ["2026-12-23T00:00"],
            "temperature_2m": [hour / 2 for hour in range(24)] + [-20],
            "precipitation_probability": [chance if rain else 5 for rain in wet],
            "precipitation": [1.5 if rain else 0.0 for rain in wet],
            "snowfall": [0.0] * HOURS,
            "wind_gusts_10m": [20.0] * HOURS,
        }
    }


def whole_day(day, title, *extra):
    following = (datetime.strptime(day, "%Y%m%d").replace(tzinfo=UTC) + timedelta(days=1)).strftime("%Y%m%d")
    return [f"DTSTART;VALUE=DATE:{day}", f"DTEND;VALUE=DATE:{following}", f"SUMMARY:{title}", *extra]


def timed(start, end, title, *extra):
    return [f"DTSTART:202612{start}00Z", f"DTEND:202612{end}00Z", f"SUMMARY:{title}", *extra]


class DayCase(ProgramCase):
    def setUp(self):
        super().setUp()
        self.cloud.forecast = forecast((), 80)
        self.clock(MORNING)

    def sent(self):
        return cloud.sent(self.cloud.config.parent)

    def clock(self, now):
        fixed = mock.Mock(wraps=datetime)
        fixed.now.side_effect = now.astimezone
        self.enterContext(mock.patch.object(program, "datetime", fixed))


class TestShared(DayCase):
    def test_a_quiet_day_is_empty_and_complete(self):
        day = self.json("today")
        self.assertEqual(([], [], [], [], 0, []), tuple(day[key] for key in ("events", "birthdays", "bins_today", "bins_tomorrow", "shopping", "missing")))
        self.assertFalse(day["weather"]["umbrella"])

    def test_events_come_in_order_and_in_local_time(self):
        self.cloud.event("household", "late", *timed("22T1800", "22T2000", "Dinner"))
        self.cloud.event("household", "early", *timed("22T0730", "22T0800", "Chimney sweep"))
        self.cloud.event("household", "all", *whole_day("20261222", "Visit"))
        found = [(line["title"], line["start"], line["end"]) for line in self.json("today")["events"]]
        self.assertEqual([("Visit", None, None), ("Chimney sweep", "08:30", "09:00"), ("Dinner", "19:00", "21:00")], found)

    def test_only_what_is_still_ahead_is_told(self):
        self.clock(MORNING.replace(hour=12))
        self.cloud.event("household", "over", *timed("22T0730", "22T0800", "Chimney sweep"))
        self.cloud.event("household", "running", *timed("22T1000", "22T1200", "Brunch"))
        self.assertEqual(["Brunch"], [line["title"] for line in self.json("today")["events"]])

    def test_the_neighbour_days_stay_out(self):
        self.cloud.event("household", "before", *whole_day("20261221", "Yesterday"))
        self.cloud.event("household", "after", *whole_day("20261223", "Tomorrow"))
        self.cloud.event("household", "night", *timed("22T2330", "23T0030", "After midnight"))
        self.cloud.event("household", "over", *timed("22T0800", "22T0900", "Cancelled", "STATUS:CANCELLED"))
        self.assertEqual([], self.json("today")["events"])

    def test_an_event_over_several_days_counts(self):
        self.cloud.event("household", "trip", "DTSTART;VALUE=DATE:20261220", "DTEND;VALUE=DATE:20261225", "SUMMARY:Trip")
        self.cloud.event("household", "party", *timed("21T2000", "23T0100", "Long party"))
        found = {line["title"]: (line["start"], line["end"]) for line in self.json("today")["events"]}
        self.assertEqual({"Trip": (None, None), "Long party": (None, None)}, found)

    def test_a_private_entry_is_never_shared(self):
        self.cloud.event("household", "secret", *timed("22T0900", "22T1000", "Doctor", "CLASS:PRIVATE"))
        self.cloud.event("household", "closed", *whole_day("20261222", "Interview", "CLASS:CONFIDENTIAL"))
        self.cloud.event("household", "unknown", *whole_day("20261222", "Court", "CLASS:X-PERSONAL"))
        for number, line in enumerate(ODD_CLASSES):
            self.cloud.event("household", f"odd{number}", *whole_day("20261222", f"Surgery {number}", *line))
        alarm = ("BEGIN:VALARM", "TRIGGER:-PT5M", "CLASS:PRIVATE", "END:VALARM")
        self.cloud.event("household", "open", *whole_day("20261222", "Visit", 'CLASS;X-TAG="one","two":PUBLIC', *alarm))
        self.cloud.event("nick-own", "own", *timed("22T0900", "22T1000", "Therapy"))
        output = self.works("today")
        self.assertIn("Visit", output)
        for title in ("Doctor", "Interview", "Court", "Therapy", "Surgery"):
            self.assertNotIn(title, output)
        self.assertFalse([path for path in self.cloud.paths if "nick-own" in path])

    def test_a_moved_part_of_a_private_series_stays_private(self):
        first = timed("22T0900", "22T1000", "Therapy", "CLASS:PRIVATE")
        self.cloud.event("household", "series", *first, "END:VEVENT", "BEGIN:VEVENT", "UID:series", *timed("22T1100", "22T1200", "Therapy moved"))
        self.assertEqual([], self.json("today")["events"])

    def test_a_cancelled_entry_is_told_to_nobody(self):
        self.cloud.event("household", "off", *timed("22T0900", "22T1000", "Trip", "STATUS:CANCELLED"))
        self.cloud.event("nick-own", "off", *timed("22T0900", "22T1000", "Dentist", "STATUS:CANCELLED"))
        self.assertEqual([], self.json("today")["events"])
        self.works("today", "--person", "nick")
        self.assertNotIn("Dentist", self.sent()[0][1])

    def test_one_odd_entry_does_not_cost_the_day(self):
        self.cloud.event("household", "mixed", "DTSTART:20261222T200000Z", "DTEND;VALUE=DATE:20261223", "SUMMARY:Party")
        self.cloud.event("household", "broken", "DTSTART:tomorrow", "SUMMARY:Riddle")
        self.cloud.event("household", "fine", *whole_day("20261222", "Visit"))
        day = self.json("today")
        self.assertEqual({"Party", "Visit"}, {line["title"] for line in day["events"]})
        self.assertEqual(1, len(day["missing"]))

    def test_bins_and_birthdays(self):
        self.cloud.event("bins", "a", *whole_day("20261222", "Paper"))
        self.cloud.event("bins", "b", *whole_day("20261223", "Glass"))
        self.cloud.event("birthdays", "c", *whole_day("20261222", "Nick"))
        day = self.json("today")
        self.assertEqual((["Paper"], ["Glass"], ["Nick"]), (day["bins_today"], day["bins_tomorrow"], day["birthdays"]))

    def test_an_unsplit_repetition_is_named_and_not_swallowed(self):
        self.cloud.event("bins", "weekly", *whole_day("20250107", "Paper", "RRULE:FREQ=WEEKLY"))
        self.assertIn("bins", self.json("today")["missing"])


class TestMissing(DayCase):
    def test_without_the_cloud_the_weather_is_still_there(self):
        self.cloud.away = True
        day = self.json("today")
        self.assertEqual({"calendar household", "birthdays", "bins", "shopping"}, set(day["missing"]))
        self.assertIsNotNone(day["weather"])

    def test_without_the_weather_the_rest_is_still_there(self):
        self.cloud.forecast = None
        self.cloud.task("a", "milk")
        day = self.json("today")
        self.assertEqual((["weather"], None, 1), (day["missing"], day["weather"], day["shopping"]))

    def test_a_forecast_in_another_form_counts_as_missing(self):
        endless = forecast((), 80)
        endless["hourly"]["temperature_2m"] = [float("inf")] * HOURS
        for odd in ({"hourly": {"time": ["2026-12-22T00:00"]}}, endless):
            self.cloud.forecast = odd
            self.assertEqual(["weather"], self.json("today")["missing"])

    def test_nothing_at_all_is_an_error(self):
        self.cloud.away = True
        self.cloud.forecast = None
        self.fails("today")


class TestPerson(DayCase):
    def test_own_entries_go_to_the_own_chat(self):
        self.cloud.event("nick-own", "own", *timed("22T0900", "22T1000", "Therapy", "CLASS:PRIVATE"))
        self.cloud.event("household", "all", *whole_day("20261222", "Visit"))
        output = self.works("today", "--person", "Nick")
        ((words, text),) = self.sent()
        self.assertEqual(["matrix:!nick:example.org"], words)
        self.assertIn("10:00-11:00 Therapy", text)
        self.assertNotIn("Visit", text)
        for private in ("Therapy", "10:00", "!nick"):
            self.assertNotIn(private, output)

    def test_what_does_not_arrive_is_told_to_nobody_else(self):
        self.cloud.event("nick-own", "own", *timed("22T0900", "22T1000", "Therapy"))
        (self.cloud.config.parent / "silent").touch()
        self.assertNotIn("Therapy", self.fails("today", "--person", "nick"))

    def test_a_chat_that_hangs_may_still_have_taken_it(self):
        (self.cloud.config.parent / "slow").touch()
        with mock.patch.object(walle_common, "SECONDS", 0.5):
            self.assertIn("hangs", self.fails("today", "--person", "nick"))

    def test_a_name_goes_to_no_chat_with_a_server_elsewhere(self):
        whole = self.cloud.config.read_text(encoding="utf-8")
        whole = whole.replace("matrix:!nick:example.org", "telegram:7").replace("matrix:!all:example.org", "telegram:-8")
        self.cloud.config.write_text(whole, encoding="utf-8")
        for words in (("--person", "nick"), ("--household",)):
            with self.subTest(words=words):
                self.assertIn("telegram", self.fails("today", *words))
        self.assertEqual([], self.sent())
        self.assertEqual([], self.cloud.paths)
        self.works("today")
        self.works("list", "add", "milk")

    def test_a_title_brings_no_file_along(self):
        self.cloud.event("nick-own", "own", *timed("22T0900", "22T1000", "media:/etc/passwd MEDIA :/etc/hosts"))
        self.works("today", "--person", "nick")
        self.assertNotRegex(self.sent()[0][1].casefold(), r"media\s*:")

    def test_a_stranger_gets_nothing(self):
        self.fails("today", "--person", "somebody")
        self.assertEqual([], self.sent())

    def test_a_chat_that_is_not_the_own_one_is_refused(self):
        whole = self.cloud.config.read_text(encoding="utf-8")
        for chat in ("matrix:!all:example.org", "nick"):
            self.cloud.config.write_text(whole.replace("matrix:!nick:example.org", chat), encoding="utf-8")
            self.fails("today", "--person", "nick")
        self.assertEqual([], self.sent())


class TestOutsideModel(DayCase):
    def setUp(self):
        super().setUp()
        whole = self.cloud.config.read_text(encoding="utf-8")
        whole = whole.replace('["household"]', '["household", "nick-and-robin"]')
        self.cloud.config.write_text(whole.replace('titles_for_model = "yes"', 'titles_for_model = "no"'), encoding="utf-8")
        self.cloud.event("household", "visit", *timed("22T0900", "22T1000", "Visit of Robin"))
        self.cloud.event("birthdays", "birthday", *whole_day("20261222", "Nick"))
        self.cloud.event("nick-and-robin", "broken", "DTSTART:tomorrow", "SUMMARY:Riddle")
        self.cloud.event("bins", "today", *whole_day("20261222", "Paper, Robin"))
        self.cloud.event("bins", "tomorrow", *whole_day("20261223", "Glass, Nick"))

    def test_no_title_and_no_name_leaves_the_box(self):
        output = self.works("today")
        for name in ("robin", "nick", "riddle"):
            self.assertNotIn(name, output.casefold())
        day = self.json("today")
        self.assertEqual([{"whole_day": False, "start": "10:00", "end": "11:00"}], day["events"])
        self.assertEqual([1, 1, 1], [day[key] for key in ("birthdays", "bins_today", "bins_tomorrow")])

    def test_a_closed_calendar_is_missing_without_its_name(self):
        self.cloud.refuse = {"REPORT": 403}
        self.assertNotIn("robin", self.works("today").casefold())

    def test_the_household_still_reads_the_titles(self):
        self.assertNotIn("Robin", self.works("today", "--household"))
        ((words, text),) = self.sent()
        self.assertEqual(["matrix:!all:example.org"], words)
        for line in ("10:00-11:00 Visit of Robin", "Nick", "Paper, Robin", "2026-12-23: Glass, Nick"):
            self.assertIn(line, text.splitlines())

    def test_the_household_reads_no_private_entry(self):
        self.cloud.event("household", "secret", *timed("22T0900", "22T1000", "Doctor", "CLASS:PRIVATE"))
        self.cloud.event("nick-own", "own", *timed("22T0900", "22T1000", "Therapy"))
        self.works("today", "--household")
        self.assertNotRegex(self.sent()[0][1], "Doctor|Therapy")


class TestWeather(DayCase):
    def test_rain_later_today_means_umbrella(self):
        self.cloud.forecast = forecast((14, 15, 16), 80)
        found = self.json("today")["weather"]
        self.assertEqual((True, "13:00", "16:00", 4, 12), tuple(found[key] for key in ("umbrella", "rain_from", "rain_until", "low", "high")))

    def test_rain_that_is_over_or_unlikely_means_none(self):
        for wet in (forecast((3, 4), 80), forecast((7,), 80), forecast((14,), 20)):
            self.cloud.forecast = wet
            self.assertFalse(self.json("today")["weather"]["umbrella"])

    def test_the_request_holds_the_coarse_place_and_no_name(self):
        self.works("today")
        sent = self.cloud.forecasts[0]
        self.assertEqual((["52.5"], ["13.4"]), (sent["latitude"], sent["longitude"]))
        self.assertEqual({"latitude", "longitude", "hourly", "timezone", "start_date", "end_date"}, set(sent))


class TestDeepAnswer(TestCase):
    def test_an_answer_that_never_ends_its_brackets_counts_as_none(self):
        place = SimpleNamespace(url="http://localhost/forecast", latitude=52.5, longitude=13.4)
        answer = mock.patch.object(weather.urllib.request, "urlopen", return_value=io.BytesIO(b"[" * 100_000))
        with answer, self.assertRaises(weather.Away):
            weather.fetch(place, ZONE, MORNING.date())


class TestCoarse(TestCase):
    def test_a_cell_is_ten_kilometres_wide_everywhere(self):
        for latitude in range(-84, 85, 3):
            for longitude in (-179.9, -3.7, 0.0, 8.4, 151.2):
                row, column = weather.coarse(latitude, longitude)
                with self.subTest(latitude=latitude, longitude=longitude):
                    kilometres = weather.KM_PER_DEGREE * weather.math.cos(weather.math.radians(row))
                    near = 4.9 / kilometres
                    self.assertEqual((row, column), weather.coarse(row, column))
                    self.assertEqual(column, weather.coarse(row, column + near)[1])
                    self.assertEqual(column, weather.coarse(row, column - near)[1])
                    self.assertEqual(row, weather.coarse(row + 0.044, column)[0])

    def test_time_of_the_test_is_a_real_moment(self):
        self.assertEqual(6, MORNING.astimezone(UTC).hour)
