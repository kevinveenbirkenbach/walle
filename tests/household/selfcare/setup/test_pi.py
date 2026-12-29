import os
import shutil
from pathlib import Path

from walle_selfcare.memory import option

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

    def bring(self):
        """Returns:
            Folder with everything the Pi got from the computer of the owner.
        """
        stage = self.root / f"{LIB}.new"
        self.make_stage(stage, "pi.toml", self.config)
        shutil.copytree(PROGRAM / "boot", stage / "boot")
        self.write(f"{LIB}.new/token", "made-up\n")
        return stage

    def install(self):
        """Returns:
            The finished setup of the Pi.
        """
        return self.start("bash", str(self.root / "install.sh"), "walle", "default")

    def set_up(self):
        """Returns:
            The finished setup of the Pi, after it got everything.
        """
        self.bring()
        return self.install()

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

    def test_writes_the_start_option_once(self):
        self.write(option.CONTROLLERS, "cpu io pids\n")
        done = self.set_up()
        once = self.read(option.FILE)
        self.assertTrue(option.asks(once))
        self.assertIn("next restart", done.stdout)
        self.assertEqual(self.set_up().returncode, 0)
        self.assertEqual(self.read(option.FILE), once)

    def test_the_first_look_comes_after_the_start_option(self):
        self.write("fails", MISHAPS[-1])
        self.assertNotEqual(self.set_up().returncode, 0)
        self.assertTrue(option.asks(self.read(option.FILE)))

    def test_start_options_that_cannot_be_read_or_written_leave_no_limit_behind(self):
        file = self.root / option.FILE
        for name, harm in (("written", file.with_name("cmdline.new").mkdir), ("read", file.unlink)):
            with self.subTest(name):
                harm()
                self.assertNotEqual(self.set_up().returncode, 0)
                self.assertEqual(list(self.root.glob("etc/systemd/system/*.d/*")), [])

    def test_limits_the_pi_does_not_take_leave_the_start_options_as_they_were(self):
        before = self.read(option.FILE)
        self.write("systemd", "\n")
        self.assertNotEqual(self.set_up().returncode, 0)
        self.assertEqual(self.read(option.FILE), before)

    def test_a_failure_leaves_nothing_half_done(self):
        for mishap in MISHAPS[-2:]:
            with self.subTest(mishap):
                self.write("fails", mishap)
                self.assertNotEqual(self.set_up().returncode, 0)
                self.write("fails", "")
                there = [name for name in (LIB, *UNITS) if (self.root / name).exists()]
                self.assertEqual((there, self.on(), self.changed([])), ([], [], []))


class SomethingIsMissing(Pi):
    def assert_names(self, missing, folder):
        """Args:
            missing: file that is taken away before the setup.
            folder: place of that file in the message.
        """
        missing.unlink()
        done = self.install()
        self.assertNotEqual(done.returncode, 0)
        self.assertIn(f"FAIL: {folder / missing.name} is missing", done.stdout)
        self.assertEqual((self.on(), (self.root / LIB).exists()), ([], False))

    def test_the_settings_on_the_pi(self):
        stage = self.bring()
        self.assert_names(stage / "pi.toml", stage)

    def test_the_token_of_the_chat(self):
        self.assert_names(self.bring() / "token", self.root / ETC)

    def hide(self, name):
        """Args:
            name: program that no folder of the search path holds any more.
        """
        (self.root / "bin" / name).unlink()
        folders = os.environ["PATH"].split(os.pathsep)
        for number, folder in enumerate(folders):
            if Path(folder, name).exists():
                folders[number] = str(self.root / f"without-{number}")
                Path(folders[number]).mkdir()
                for program in Path(folder).iterdir():
                    if program.name != name:
                        Path(folders[number], program.name).symlink_to(program.absolute())
        self.enter({"PATH": os.pathsep.join(folders)})

    def test_a_program_on_the_pi(self):
        self.hide("vcgencmd")
        done = self.set_up()
        self.assertNotEqual(done.returncode, 0)
        self.assertIn("vcgencmd is not installed on the Pi", done.stdout)
        self.assertEqual((self.on(), (self.root / LIB).exists()), ([], False))

    def test_the_settings_on_the_computer_of_the_owner(self):
        walle = self.root / "walle"
        for name in ("scripts/config.sh", "scripts/lib.sh"):
            self.write(f"walle/{name}", (ROOT / name).read_text("utf-8"))
        shutil.copytree(PROGRAM, walle / PROGRAM.relative_to(ROOT))
        shutil.copy(ROOT / "inventory/config.env.example", walle / "config.env")
        settings = self.root / "inventory/selfcare/pi.toml"
        self.enter(
            {
                "HOME": str(self.root),
                "XDG_RUNTIME_DIR": str(self.root),
                "INVENTORY_DIR": str(settings.parents[1]),
            }
        )
        done = self.start("bash", str(walle / PROGRAM.relative_to(ROOT) / "pi.sh"))
        self.assertNotEqual(done.returncode, 0)
        self.assertIn(f"FAIL: {settings} is missing", done.stderr)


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

    def test_start_options_that_cannot_be_read_bring_the_old_version_back(self):
        self.old_version(True)
        (self.root / option.FILE).unlink()
        self.assertNotEqual(self.set_up().returncode, 0)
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
