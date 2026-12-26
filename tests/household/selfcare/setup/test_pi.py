import shutil

from .. import PROGRAM, ROOT
from ._rig import Machine

ETC, LIB = "etc/walle-selfcare", "usr/local/lib/walle-selfcare"
UNITS = [
    f"etc/systemd/system/walle-{name}"
    for name in (
        *("watch.service", "watch.timer", "sign.service", "sign.timer"),
        "goodbye.service",
    )
]
FILES = [f"{LIB}/walle_selfcare/old", *UNITS]
FILES += [f"{ETC}/{name}" for name in ("pi.toml", "token", "box.env")]
TIMERS = ("walle-watch.timer", "walle-sign.timer")
RUNNING = (*TIMERS, "walle-goodbye.service")
MISHAPS = (
    "cp -Rp|",
    "install |walle-goodbye.service|",
    "systemctl enable|",
    "mv |.next |/walle-goodbye.service",
    "systemctl start |walle-watch.service",
)


class Pi(Machine):
    def setUp(self):
        super().setUp()
        self.place()
        (self.root / "var/lib/incus/storage-pools/walle").mkdir(parents=True)
        script = (ROOT / "scripts/pi/remote/household/selfcare/install.sh").read_text("utf-8")
        self.write("install.sh", self.moved(script))

    def set_up(self):
        """Returns:
            The finished setup of the Pi.
        """
        stage = self.root / f"{LIB}.new"
        self.make_stage(stage, "pi.toml", self.config)
        shutil.copytree(PROGRAM / "boot", stage / "boot")
        self.write(f"{LIB}.new/token", "made-up\n")
        return self.start("bash", str(self.root / "install.sh"), "walle", "default")

    def old_version(self, running):
        """Args:
            running: False when the owner had switched it off.
        """
        self.was_there([*FILES, f"{ETC}/sign_key", f"{ETC}/known_hosts"])
        if running:
            self.start("systemctl", "enable", "--now", *RUNNING)

    def on(self):
        """Returns:
            Timers that run now.
        """
        return [timer for timer in TIMERS if self.is_on(timer)]


class FirstTime(Pi):
    def test_ends_with_a_running_watcher(self):
        done = self.set_up()
        self.assertEqual(done.returncode, 0, done.stdout + done.stderr)
        self.assertEqual(self.on(), ["walle-watch.timer"])
        self.assertEqual(len(self.messages()), 1)
        self.assertEqual(self.changed([]), [])

    def test_a_failure_leaves_nothing_half_done(self):
        for mishap in MISHAPS[-2:]:
            with self.subTest(mishap):
                self.write("fails", mishap)
                self.assertNotEqual(self.set_up().returncode, 0)
                self.write("fails", "")
                there = [name for name in (LIB, *UNITS) if (self.root / name).exists()]
                self.assertEqual((there, self.on(), self.changed([])), ([], [], []))


class Upgrade(Pi):
    def test_replaces_the_old_version(self):
        self.old_version(True)
        done = self.set_up()
        self.assertEqual(done.returncode, 0, done.stdout + done.stderr)
        self.assertEqual(self.on(), list(TIMERS))
        self.assertEqual(len(self.changed(FILES)), len(FILES))

    def test_a_failure_brings_the_old_version_back(self):
        for mishap in MISHAPS:
            with self.subTest(mishap):
                self.old_version(True)
                self.write("fails", mishap)
                self.assertNotEqual(self.set_up().returncode, 0)
                self.write("fails", "")
                self.assertEqual((self.changed(FILES), self.on()), ([], list(TIMERS)))

    def test_a_connection_that_ends_brings_the_old_version_back(self):
        for last in ("systemctl daemon-reload|", MISHAPS[4]):
            with self.subTest(last):
                self.old_version(True)
                self.write("cut", last)
                self.set_up()
                self.write("cut", "")
                self.assertEqual((self.changed(FILES), self.on()), ([], list(TIMERS)))

    def test_a_connection_that_ends_between_two_renames_leaves_no_gap(self):
        for last in ("mv |.old", MISHAPS[3]):
            with self.subTest(last):
                self.old_version(True)
                self.write("cut", last)
                done = self.set_up()
                self.write("cut", "")
                self.assertEqual(done.returncode, 0, done.stdout + done.stderr)
                self.assertEqual(len(self.changed(FILES)), len(FILES))

    def assert_failure_leaves_on(self, timers):
        """Args:
            timers: those that must run after a failed setup.
        """
        self.write("fails", MISHAPS[-1])
        self.assertNotEqual(self.set_up().returncode, 0)
        self.assertEqual((self.changed(FILES), self.on()), ([], timers))

    def test_a_failure_leaves_a_stopped_timer_stopped(self):
        self.old_version(True)
        self.start("systemctl", "stop", "walle-watch.timer")
        self.assert_failure_leaves_on(["walle-sign.timer"])

    def test_a_failure_does_not_wake_a_version_somebody_switched_off(self):
        self.old_version(False)
        self.assert_failure_leaves_on([])

    def test_says_so_when_even_the_way_back_fails(self):
        self.old_version(True)
        self.write("fails", f"{MISHAPS[-1]}\nmv |.old |")
        done = self.set_up()
        self.assertNotEqual(done.returncode, 0)
        kept = [path for path in self.changed([]) if path.name.endswith(".old")]
        self.assertEqual(len(kept), len(UNITS) + 4)
        self.assertIn(".old", done.stdout)
