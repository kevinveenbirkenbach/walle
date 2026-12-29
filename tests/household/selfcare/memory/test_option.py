import os

from walle_selfcare.memory import option
from walle_selfcare.store import NAME

from .. import SECOND
from .._rig import Rig

FILE = option.FILE
CONTROLLERS = option.CONTROLLERS
DAY = 86400
PLAIN = (
    "root=/dev/mapper/root rootwait\n",
    "console=serial0,115200 console=tty1 root=/dev/mapper/root  rootwait quiet \r\n",
    'dyndbg="file drivers/usb/* +p" root=PARTUUID=1-02',
    "cgroup_memory=1 cgroup_enable=cpuset root=/dev/mapper/root\nsecond line\n",
)


class Limits(Rig):
    def setUp(self):
        super().setUp()
        self.write(CONTROLLERS, "cpu io pids\n")

    def restart(self, controllers):
        """Args:
            controllers: what the kernel can limit after the new start.
        """
        self.start_again(SECOND)
        self.write(CONTROLLERS, controllers)

    def do(self, task):
        """Args:
            task: limits, limits-on or limits-off.

        Returns:
            What it said, after it succeeded.
        """
        status, said, complained = self.finish(task)
        self.assertEqual(status, 0, complained)
        return said


class StartOption(Limits):
    def test_is_added_once_and_every_other_option_stays(self):
        for text in PLAIN:
            with self.subTest(text):
                self.write(FILE, text)
                self.do("limits-on")
                once = (self.root / FILE).read_bytes()
                self.assertEqual(once.decode().replace(f" {option.OPTION}", "", 1), text)
                self.assertTrue(option.asks(once.decode().partition("\n")[0]))
                self.do("limits-on")
                self.assertEqual((self.root / FILE).read_bytes(), once)

    def test_undo_brings_the_file_back_as_it_was(self):
        for text in PLAIN:
            with self.subTest(text):
                self.write(FILE, text)
                self.do("limits-on")
                self.do("limits-off")
                self.assertEqual((self.root / FILE).read_bytes().decode(), text)

    def test_undo_without_the_option_changes_nothing(self):
        before = (self.root / FILE).stat().st_mtime_ns
        self.assertIn("was not there", self.do("limits-off"))
        self.assertEqual((self.root / FILE).stat().st_mtime_ns, before)

    def test_wins_over_a_switch_that_stands_before_it(self):
        self.write(FILE, "cgroup_enable=memory cgroup_disable=cpu,memory rootwait\n")
        self.do("limits-on")
        self.assertTrue(option.asks(self.read(FILE)))

    def test_a_file_that_cannot_be_right_stays_as_it_is(self):
        for text in ("", "\nroot=/dev/mapper/root\n"):
            with self.subTest(text):
                self.write(FILE, text)
                self.assertEqual(self.finish("limits-on")[0], 1)
                self.assertEqual(self.read(FILE), text)
        (self.root / FILE).unlink()
        self.assertEqual(self.finish("limits-on")[0], 1)
        self.assertFalse((self.root / FILE).exists())

    def test_a_full_start_disk_keeps_the_old_file(self):
        (self.root / FILE).with_name("cmdline.new").symlink_to("/dev/full")
        self.assertEqual(self.finish("limits-on")[0], 1)
        self.assertEqual(self.read(FILE), "root=/dev/mapper/root rootwait\n")
        self.assertEqual(os.listdir((self.root / FILE).parent), ["cmdline.txt"])


class Sentence(Limits):
    def test_names_the_next_restart_and_restarts_nothing(self):
        self.assertIn("next restart", self.do("limits-on"))
        self.assertIn("next restart", self.do("limits"))
        asked = {line.split()[1] for line in self.calls("systemctl")}
        self.assertEqual(asked, {"--version", "list-units", "daemon-reload"})

    def test_says_after_the_restart_whether_the_limits_work(self):
        self.do("limits-on")
        self.restart("cpu io memory pids\n")
        self.assertEqual(self.do("limits").strip(), option.WORKS)

    def test_says_that_the_kernel_did_not_take_the_option(self):
        self.do("limits-on")
        self.restart("cpu io pids\n")
        self.assertEqual(self.do("limits").strip(), option.REFUSED)

    def test_names_the_step_when_the_option_is_missing(self):
        self.assertEqual(self.do("limits").strip(), option.MISSING)


class DailyLook(Limits):
    def shown_limits(self):
        """Returns:
            What walle himself can read about his limits in his box.
        """
        return self.look_file()["limits"]

    def test_tells_once_that_the_limits_work_after_the_restart(self):
        self.do("limits-on")
        self.assertEqual(self.minute(50), [])
        self.assertEqual(self.shown_limits(), option.WAITS)
        self.restart("cpu io memory pids\n")
        self.assertEqual(self.minute(50), [option.WORKS])
        self.pass_time(DAY)
        self.assertEqual(self.minute(50), [])
        self.assertEqual(self.shown_limits(), option.WORKS)

    def test_a_lost_value_file_does_not_make_him_wait_for_the_next_restart_forever(self):
        self.do("limits-on")
        (self.root / "var" / NAME).unlink()
        self.assertEqual(self.minute(50), [])
        self.assertEqual(self.shown_limits(), option.WAITS)
        self.restart("cpu io pids\n")
        self.assertEqual(self.minute(50), [option.REFUSED])

    def test_tells_once_a_day_that_the_limits_do_not_work(self):
        self.do("limits-on")
        self.restart("cpu io pids\n")
        self.assertEqual(self.minute(50), [option.REFUSED])
        self.pass_time(DAY // 2)
        self.assertEqual(self.minute(50), [])
        self.pass_time(DAY // 2)
        self.assertEqual(self.minute(50), [option.REFUSED])

    def test_says_nothing_about_limits_the_owner_switched_off(self):
        self.do("limits-on")
        self.do("limits-off")
        self.restart("cpu io pids\n")
        self.assertEqual(self.minute(50), [])
        self.assertEqual(self.shown_limits(), option.UNDONE)
