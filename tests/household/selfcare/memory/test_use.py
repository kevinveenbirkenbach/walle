from walle_selfcare.memory import option, table, use

from .._rig import Rig

GROUPS = "sys/fs/cgroup"
BOX = f"{GROUPS}/lxc.payload.walle"


class Use(Rig):
    def group(self, folder, takes, limit):
        """Args:
            folder: group of the kernel below the stand-in machine.
            takes: MiB in use, without 50 more for copies of files.
            limit: MiB it may take, or max.
        """
        self.write(f"{folder}/memory.current", f"{(takes + 50) << 20}\n")
        self.write(f"{folder}/memory.stat", f"anon 1\nactive_file {20 << 20}\ninactive_file {30 << 20}\n")
        self.write(f"{folder}/memory.max", f"{limit if limit == 'max' else limit << 20}\n")

    def seen(self):
        """Returns:
            What each running program takes and may take, by its name.
        """
        return {one.row.program: (one.takes, one.limits) for one in use.look(self.place())}

    def test_reads_programs_of_the_pi_and_of_the_box_without_the_copies_of_files(self):
        self.group(f"{GROUPS}/system.slice/walle-watch.service", 40, 200)
        self.group(f"{BOX}/system.slice/walle-voice.service", 700, 1200)
        seen = self.seen()
        self.assertEqual(seen["walle-watch"], ([40], [200]))
        self.assertEqual(seen["walle-voice"], ([700], [1200]))
        self.assertEqual(seen[table.WALLE], ([800], [3840]))
        self.assertNotIn("walle-sign", seen)

    def test_finds_each_unit_of_one_program_wherever_it_runs(self):
        self.group(f"{GROUPS}/walle.slice/walle-backup@night.service", 100, 512)
        self.group(f"{GROUPS}/system.slice/system-walle.slice/walle-backup@watch.service", 30, "max")
        self.assertEqual(self.seen()["walle-backup@"], ([30, 100], [None, 512]))

    def test_knows_the_other_boxes_by_their_names(self):
        self.group(f"{GROUPS}/lxc.payload.home-nest_nest", 500, 2048)
        self.group(f"{GROUPS}/lxc.payload.walle-second_walle-second", 300, 1024)
        self.group(f"{GROUPS}/lxc.payload.other_box", 9, 9)
        seen = self.seen()
        self.assertEqual((seen[table.HOME][0], seen[table.SECOND][0]), ([500], [300]))
        self.assertEqual(len(use.boxes(self.place())), 3)

    def test_the_daily_look_names_a_program_without_the_limit_of_the_table(self):
        self.minute(50)
        self.assertEqual(self.look_file()["limits"], option.WORKS)
        self.group(f"{BOX}/system.slice/walle-voice.service", 700, "max")
        self.assertEqual(self.minute(50), [])
        told = self.minute(50)
        self.assertEqual(len(told), 1)
        self.assertIn("walle-voice", told[0])
        self.assertIn("make setup-selfcare", told[0])
        self.assertEqual(self.look_file()["limits"], told[0])
        self.assertEqual(self.minute(50), [])

    def test_a_box_with_another_limit_comes_with_the_number_it_needs(self):
        limit = table.limit(table.BOX, table.WALLE, "pi")
        self.group(BOX, 700, limit + 1)
        self.minute(50)
        (told,) = self.minute(50)
        self.assertIn(f"{limit + 1} MiB instead of {limit} MiB", told)
        self.assertIn("make deploy-pi", told)

    def test_a_box_that_got_less_by_the_owner_is_no_trouble(self):
        self.group(BOX, 700, 3000)
        self.assertEqual([self.minute(50) for _ in range(2)], [[], []])
        self.assertEqual(self.look_file()["limits"], option.WORKS)
