import shutil

from .. import PROGRAM, ROOT
from .._rig import example, toml
from ._rig import OLD, Machine

ETC, TOOLS = "etc/walle-selfcare", "etc/initramfs-tools"
KEPT = "var/lib/walle-selfcare/before"
PACKAGES = "var/lib/dpkg/status"
HOOKS = [
    f"{TOOLS}/{name}/walle-locked"
    for name in ("hooks", "scripts/init-premount", "scripts/init-bottom")
]
MINE = [*HOOKS, f"{ETC}/locked/target.env", f"{ETC}/locked/known_hosts"]
IMAGES = ["boot/initrd.img-6.12", "boot/firmware/initramfs_2712"]


class Locked(Machine):
    def setUp(self):
        super().setUp()
        for hook in HOOKS:
            (self.root / hook).parent.mkdir(parents=True)
        self.write(f"{ETC}/locked/key", "made-up\n")
        self.write(f"{ETC}/known_hosts", "walle-lookout ssh-ed25519 made-up\n")
        self.write(f"{ETC}/pi.toml", toml(example("pi")))
        self.was_there([*IMAGES, "var/lib/initramfs-tools/6.12"])
        self.write(PACKAGES, "today's packages\n")
        boot = self.root / "usr/local/lib/walle-selfcare/boot"
        shutil.copytree(PROGRAM / "boot", boot)
        script = (ROOT / "scripts/pi/remote/household/selfcare/locked.sh").read_text("utf-8")
        self.write("locked.sh", self.moved(script))

    def set_up(self, how, mishaps):
        """Args:
            how: how the start images become: good, poor or broken.
            mishaps: commands that fail, one per line.

        Returns:
            The finished setup of the boot sign.
        """
        self.write("build", how)
        self.write("fails", mishaps)
        return self.start("bash", str(self.root / "locked.sh"), "walle", "default")

    def kept(self):
        """Returns:
            The contents of all files set aside before a try.
        """
        files = [path for path in (self.root / KEPT).rglob("*") if path.is_file()]
        return {path.read_text("utf-8") for path in files}

    def assert_fails_without_a_trace(self, how, mishaps):
        """Args:
            how: how the start images become: good, poor or broken.
            mishaps: commands that fail, one per line.
        """
        self.assertNotEqual(self.set_up(how, mishaps).returncode, 0)
        there = [name for name in MINE if (self.root / name).exists()]
        self.assertEqual((there, self.changed(IMAGES)), ([], []))

    def test_puts_the_sign_into_every_start_image(self):
        done = self.set_up("good", "")
        self.assertEqual(done.returncode, 0, done.stdout + done.stderr)
        for image in IMAGES:
            self.assertIn("walle-locked", self.read(image))
        self.assertFalse((self.root / KEPT).exists())

    def test_a_failure_brings_hooks_and_images_back(self):
        self.was_there(MINE)
        for how, mishap in (
            ("broken", ""),
            ("poor", ""),
            ("good", "install |init-bottom/walle-locked"),
            ("good", "dbclient|"),
        ):
            with self.subTest(how=how, mishap=mishap):
                self.assertNotEqual(self.set_up(how, mishap).returncode, 0)
                self.assertEqual(self.changed([*MINE, *IMAGES]), [])
                self.assertFalse((self.root / KEPT).exists())

    def test_a_first_failure_leaves_no_hook(self):
        self.assert_fails_without_a_trace("broken", "")

    def test_a_first_try_cut_off_by_a_power_loss_leaves_no_hook(self):
        self.set_up("broken", f"cp |{KEPT}/|")
        for hook in HOOKS:
            self.write(hook, "from the try that was cut off\n")
        self.assert_fails_without_a_trace("good", "dbclient|")

    def test_a_try_cut_off_before_a_restart_or_an_update_brings_no_old_image(self):
        for name, content in (
            (f"{KEPT}.since", "an earlier start\n"),
            (PACKAGES, "a newer kernel\n"),
        ):
            with self.subTest(name):
                self.was_there([*MINE, *IMAGES])
                self.set_up("broken", f"cp |{KEPT}/|")
                self.write(name, content)
                done = self.set_up("good", "dbclient|")
                self.assertNotEqual(done.returncode, 0)
                images = [self.read(image) for image in IMAGES]
                self.assertTrue(all("cryptroot" in image for image in images))
                self.assertEqual(self.changed(MINE), [])
                self.assertFalse((self.root / KEPT).exists())

    def test_keeps_everything_while_new_images_cannot_be_built(self):
        self.was_there(MINE)
        self.set_up("broken", f"cp |{KEPT}/|")
        self.write(PACKAGES, "a newer kernel\n")
        done = self.set_up("broken", "")
        self.assertNotEqual(done.returncode, 0)
        self.assertIn(str(self.root / KEPT), done.stdout)
        self.assertEqual(self.kept(), {OLD})

    def test_a_failed_way_back_is_told_and_ends_with_the_next_good_try(self):
        self.was_there(MINE)
        good_way = self.set_up("broken", "").stdout.splitlines()[-1]
        failed = self.set_up("broken", f"cp |{KEPT}/|")
        self.assertNotEqual(failed.returncode, 0)
        self.assertNotEqual(failed.stdout.splitlines()[-1], good_way)
        self.assertIn(str(self.root / KEPT), failed.stdout)
        self.assertEqual(self.kept(), {OLD})
        self.assertNotEqual(self.set_up("broken", "").returncode, 0)
        self.assertEqual(self.changed([*MINE, *IMAGES]), [])
        self.assertEqual(self.set_up("good", "").returncode, 0)
