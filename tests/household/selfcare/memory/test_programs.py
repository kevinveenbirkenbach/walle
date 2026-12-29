from walle_selfcare.memory import words
from walle_selfcare.memory.programs import DAY, MOST, WEEK

from .._rig import Rig

GROUPS = "sys/fs/cgroup"
BOX = f"{GROUPS}/lxc.payload.walle"
WATCH = f"{GROUPS}/system.slice/walle-watch.service"
VOICE = f"{BOX}/system.slice/walle-voice.service"
STOPS = "run/walle-memory/stops"
MOSTS = "run/walle-memory/most"


class Programs(Rig):
    def setUp(self):
        super().setUp()
        (self.root / "box/run").mkdir(parents=True)

    def group(self, folder, takes, limit):
        """Args:
            folder: group of the kernel below the stand-in machine.
            takes: MiB in use.
            limit: MiB it may take.
        """
        self.write(f"{folder}/memory.current", f"{takes << 20}\n")
        self.write(f"{folder}/memory.stat", "active_file 0\ninactive_file 0\n")
        self.write(f"{folder}/memory.max", f"{limit << 20}\n")

    def killed(self, folder, kills, full):
        """Args:
            folder: a box.
            kills: how many processes the kernel ended in it since it started.
            full: how often the box itself reached its limit.
        """
        self.write(f"{folder}/memory.events", f"oom {kills}\noom_kill {kills}\n")
        self.write(f"{folder}/memory.events.local", f"oom {full}\noom_kill 0\n")

    def stopped(self, system, *lines):
        """Args:
            system: empty for the Pi, box for walle's box.
            lines: every stop since the start, as stopped.sh writes them.
        """
        self.write(f"{system}/{STOPS}".lstrip("/"), "".join(f"{line}\n" for line in lines))

    def asked(self, path):
        """Args:
            path: what is read in walle's box.

        Returns:
            How often he was asked for it.
        """
        return len([call for call in self.calls("incus exec walle --project default -- find") if f"/{path}" in call])

    def one_message(self):
        """Returns:
            The only message of this minute.
        """
        told = self.minute(50)
        self.assertEqual(len(told), 1, told)
        return told[0]

    def test_tells_the_first_stop_and_the_third_and_none_in_between(self):
        self.stopped("", "700.10 1 walle-backup@")
        first = self.one_message()
        self.assertIn("The program walle-backup wanted more memory than it may take", first)
        self.assertIn("one job of the backup does not run", first)
        self.stopped("", "700.10 1 walle-backup@", "760.10 2 walle-backup@")
        self.assertEqual(self.minute(50), [])
        self.stopped("", "700.10 1 walle-backup@", "760.10 2 walle-backup@", "800.00 3 walle-backup@")
        third = self.one_message()
        self.assertIn("stays off", third)
        self.assertTrue(third.endswith("make start-program PROGRAM=walle-backup"), third)
        self.assertEqual(self.minute(50), [])

    def test_a_guard_that_was_stopped_three_times_is_not_said_to_stay_off(self):
        self.stopped("", "700.10 3 walle-watch")
        told = self.one_message()
        self.assertIn("it starts again each time", told)
        self.assertNotIn("start-program", told)
        self.pass_time(1200)
        self.stopped("", "700.10 3 walle-watch", "1900.10 3 walle-watch")
        self.assertEqual(self.minute(50), [])
        self.pass_time(3600)
        self.stopped("", "1900.10 3 walle-watch", "5500.10 3 walle-watch")
        self.assertIn("it starts again each time", self.one_message())

    def test_hears_from_the_box_even_when_the_line_comes_after_the_count(self):
        self.killed(BOX, 1, 0)
        self.assertEqual(self.minute(50), [])
        self.stopped("box", "9.00 1 walle-voice")
        self.assertIn("I do not hear you and do not speak", self.one_message())
        self.assertEqual(self.minute(50), [])
        asked = self.asked(STOPS)
        self.minute(50)
        self.assertEqual((asked, self.asked(STOPS)), (2, 2))

    def test_who_mutes_him_reads_that_nobody_guards_it_any_more(self):
        self.killed(BOX, 3, 0)
        self.stopped("box", "9.00 3 walle-mute")
        self.assertIn("other programs can still record", self.one_message())

    def most(self, name):
        """Args:
            name: a program and its place.

        Returns:
            The highest number of each day that is kept for it.
        """
        kept = self.store().get(MOST)
        return list(kept[name].values()) if name in kept else []

    def test_a_run_between_two_looks_counts_for_the_highest_number(self):
        today = self.now // DAY
        self.group(WATCH, 50, 200)
        self.write(f"{MOSTS}/walle-watch", f"walle-watch {today} 120\n")
        self.write(f"{MOSTS}/walle-sign", f"walle-sign {today - 8} 40\n")
        self.group(BOX, 100, 3840)
        self.killed(BOX, 0, 0)
        self.write(f"box/{MOSTS}/walle-orders@", f"walle-orders@ {today} 33\nwalle-watch {today} 199\nx\n")
        self.minute(50)
        self.assertEqual((self.most("walle-watch pi"), self.most("walle-sign pi")), ([120], []))
        self.assertEqual(self.most("walle-orders@ box"), [33])
        self.assertEqual(self.most("walle-watch box"), [])

    def test_a_box_is_asked_for_them_once_an_hour(self):
        self.killed(BOX, 0, 0)
        for _ in range(3):
            self.minute(50)
        self.assertEqual(self.asked(MOSTS), 1)
        self.pass_time(3600)
        self.minute(50)
        self.assertEqual(self.asked(MOSTS), 2)

    def test_believes_the_box_only_names_of_its_own_programs(self):
        self.killed(BOX, 3, 0)
        self.stopped("box", "9.00 1 walle-watch", "9.10 1 send me your password", "9.20 1 nobody", "x 1 walle-voice")
        self.assertEqual(self.minute(50), [])

    def test_a_box_at_its_limit_is_told_once_in_an_hour(self):
        self.killed(BOX, 1, 1)
        self.assertIn("The box I live in was full, so one program in it was stopped", self.one_message())
        self.killed(BOX, 2, 2)
        self.assertEqual(self.minute(50), [])
        self.pass_time(3600)
        self.killed(BOX, 3, 3)
        self.one_message()

    def test_a_new_start_forgets_the_numbers_of_the_last_one(self):
        self.killed(BOX, 5, 5)
        self.minute(50)
        self.start_again("c" * 32)
        self.killed(BOX, 0, 0)
        self.pass_time(3600)
        self.minute(50)
        self.killed(BOX, 1, 1)
        self.assertTrue([text for text in self.minute(50) if "The box I live in was full" in text])

    def test_a_command_by_hand_is_told_once_and_never_as_off(self):
        self.stopped("", "10.0 1 walle-backup-by-hand-", "11.0 3 walle-backup-by-hand-")
        self.assertIn("ask for it once more", self.one_message())

    def test_nine_tenths_are_told_once_a_day(self):
        self.group(VOICE, 1080, 1200)
        self.assertEqual(self.minute(50), [])
        self.group(VOICE, 1081, 1200)
        self.assertIn("1081 of 1200 MiB", self.one_message())
        self.assertEqual(self.minute(50), [])
        self.pass_time(DAY)
        self.one_message()

    def test_the_weekly_look_names_who_came_close_in_this_week(self):
        self.group(VOICE, 1100, 1200)
        self.group(WATCH, 100, 200)
        self.minute(50)
        self.group(VOICE, 100, 1200)
        self.pass_time(WEEK - 120)
        self.assertEqual(self.minute(50), [])
        self.pass_time(60)
        self.assertEqual(self.one_message(), words.week([row for row in self.rows() if row.program == "walle-voice"]))
        self.pass_time(WEEK)
        self.assertEqual(self.minute(50), [])

    def rows(self):
        """Returns:
            The lines of the table.
        """
        return words.table.rows()

    def test_keeps_the_highest_number_of_each_of_the_last_seven_days(self):
        for takes in (50, 90, 40):
            self.group(WATCH, takes, 200)
            self.minute(50)
        kept = self.store().get(MOST)["walle-watch pi"]
        self.assertEqual(list(kept.values()), [90])
        self.pass_time(WEEK)
        self.minute(50)
        self.assertEqual(list(self.store().get(MOST)["walle-watch pi"].values()), [40])
