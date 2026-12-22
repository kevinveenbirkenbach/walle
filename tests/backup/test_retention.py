import datetime
import unittest

from scripts.backup.pi.walle_backup.night import expired
from scripts.backup.pi.walle_backup.repo import Copy

NOW = datetime.datetime(2026, 12, 21, 22, 30, tzinfo=datetime.timezone.utc)
KEEP = (7, 4, 6)


def copy(days: float, *tags: str) -> Copy:
    return Copy(f"{days}-{'-'.join(tags)}", NOW - datetime.timedelta(days=days), tags or ("good", "night"), "/box")


class RetentionTest(unittest.TestCase):
    def kept(self, copies, keep=KEEP):
        gone = {item.id for item in expired(copies, keep, NOW)}
        return [item for item in copies if item.id not in gone]

    def test_a_year_of_nights_leaves_the_asked_number(self):
        kept = self.kept([copy(day) for day in range(365)])
        self.assertEqual({item.time.date() for item in kept} & {(NOW - datetime.timedelta(days=d)).date() for d in range(7)},
                         {(NOW - datetime.timedelta(days=d)).date() for d in range(7)})
        self.assertEqual(len({(item.time.year, item.time.month) for item in kept}), 6)
        self.assertLessEqual(len(kept), 7 + 4 + 6)

    def test_every_kept_week_holds_its_newest_copy(self):
        copies = [copy(day) for day in range(60)]
        weeks = {}
        for item in copies:
            weeks.setdefault(tuple(item.time.isocalendar())[:2], item)
        kept = {item.id for item in self.kept(copies)}
        for newest in list(weeks.values())[:4]:
            self.assertIn(newest.id, kept)

    def test_the_newest_good_copy_stays_whatever_the_numbers_say(self):
        copies = [copy(900), copy(901), copy(902)]
        self.assertEqual(self.kept(copies, (0, 0, 0)), [copies[0]])

    def test_a_newer_damaged_copy_does_not_push_out_the_good_one(self):
        good, bad = copy(30), copy(1, "damaged", "night")
        self.assertIn(good, self.kept([bad, good], (0, 0, 0)))

    def test_nothing_goes_while_no_copy_is_good(self):
        copies = [copy(day, "damaged", "night") for day in range(100, 140)]
        self.assertEqual(self.kept(copies, (1, 0, 0)), copies)

    def test_a_copy_saved_before_a_restore_stays_two_weeks(self):
        young, old = copy(13, "good", "before-restore"), copy(15, "good", "before-restore")
        kept = self.kept([copy(0), young, old])
        self.assertIn(young, kept)
        self.assertNotIn(old, kept)

    def test_a_saved_copy_takes_no_place_of_a_night(self):
        copies = [copy(day) for day in range(3)] + [copy(day + 0.1, "good", "before-restore") for day in range(3)]
        kept = [item for item in self.kept(copies, (3, 0, 0)) if item.kind == "night"]
        self.assertEqual(len(kept), 3)
