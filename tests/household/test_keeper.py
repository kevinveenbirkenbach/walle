import contextlib
import io
import os
import stat
import subprocess
import sys
from unittest import mock, skipUnless

from walle_guest import closing, keeper, settings

from . import cloud
from .test_guest import RESIDENT, GuestCase

NOBODY = 65534
OPEN = "import sys; open(sys.argv[1])"
WRITE = """
import mmap, os, sys
target = open(sys.argv[1], "r+b")
if len(sys.argv) > 2:
    kept = mmap.mmap(target.fileno(), 0)
    target.close()
    os.closerange(3, 9)
print("ready", flush=True)
sys.stdin.read()
"""


def rights(path):
    return stat.S_IMODE(path.stat().st_mode)


class KeeperCase(GuestCase):
    def setUp(self):
        super().setUp()
        self.camera.chmod(0o660)
        self.enterContext(mock.patch.dict(os.environ, {"PATH": f"{self.root / 'bin'}:{os.environ['PATH']}"}))
        self.enterContext(mock.patch.object(keeper, "LOOK", 0))
        self.enterContext(contextlib.redirect_stderr(io.StringIO()))
        self.keeper = keeper.Keeper(settings.load(self.config))

    def told(self):
        return [text for (chat,), text in cloud.sent(self.root) if chat == "matrix:!all:example.org"]


class TestDevices(KeeperCase):
    def test_nobody_opens_a_device_while_guest_mode_is_on(self):
        self.works("on")
        self.assertEqual(0, rights(self.camera))
        self.works("on")
        self.off()
        self.assertEqual(0o660, rights(self.camera))

    @skipUnless(os.geteuid() == 0, "needs root to act as somebody else")
    def test_a_program_without_root_gets_neither_picture_nor_sound(self):
        self.camera.chmod(0o666)
        for folder in (self.root, self.camera.parent):
            folder.chmod(0o755)
        command = [sys.executable, "-c", OPEN, str(self.camera)]
        self.assertEqual(0, subprocess.run(command, user=NOBODY, check=False).returncode)
        self.works("on")
        self.assertNotEqual(0, subprocess.run(command, user=NOBODY, stderr=subprocess.DEVNULL, check=False).returncode)

    def test_an_open_device_is_an_error(self):
        self.works("on")
        self.camera.chmod(0o660)
        self.assertIn(str(self.camera), self.fails("status"))

    def test_a_device_that_comes_later_is_closed_too(self):
        self.works("on")
        late = self.root / "dev" / "video1"
        late.touch(mode=0o640)
        self.camera.unlink()
        self.camera.touch()
        self.camera.chmod(0o600)
        self.assertTrue(self.keeper.tick())
        self.assertEqual((0, 0), (rights(late), rights(self.camera)))
        self.off()
        self.assertEqual((0o640, 0o600), (rights(late), rights(self.camera)))

    def test_a_restart_closes_the_devices_before_anything_else(self):
        self.works("on")
        self.camera.chmod(0o660)
        self.works("keep", "--once")
        self.assertEqual(0, rights(self.camera))
        self.off()
        self.assertEqual(0o660, rights(self.camera))
        self.works("keep", "--once")
        self.assertEqual(0o660, rights(self.camera))


class TestWatch(KeeperCase):
    def test_it_brings_back_what_somebody_removes(self):
        self.works("on")
        self.mute.unlink()
        self.state_file.unlink()
        (self.root / "etc" / "tmpfiles.d" / "walle-guest.conf").unlink()
        self.assertTrue(self.keeper.tick())
        self.works("status")
        self.assertEqual([], self.told())

    def test_the_household_reads_once_that_something_is_open(self):
        self.works("on")
        self.ears.touch()
        for _ in range(3):
            self.keeper.tick()
        (text,) = self.told()
        self.assertIn("ears.service", text)

    def test_what_the_chat_did_not_take_is_told_later(self):
        self.works("on")
        self.ears.touch()
        (self.root / "silent").touch()
        self.keeper.tick()
        (self.root / "silent").unlink()
        self.keeper.tick()
        self.assertEqual(1, len(self.told()))

    def test_a_new_memory_file_is_closed_and_opens_again(self):
        self.works("on")
        new = self.root / "memories" / "new.md"
        new.touch(mode=0o640)
        self.keeper.tick()
        self.assertFalse(rights(new) & 0o222)
        self.off()
        self.assertEqual(0o640, rights(new))

    def test_guest_mode_without_a_keeper_is_not_tight(self):
        self.works("on")
        (self.root / "keeper-run").unlink()
        self.assertIn("keeper.service", self.fails("status"))

    def test_it_ends_with_guest_mode(self):
        self.works("on")
        self.assertTrue(self.keeper.tick())
        self.off()
        self.works("keep")


class TestButton(KeeperCase):
    def setUp(self):
        super().setUp()
        self.mute.parent.mkdir()
        self.mute.write_text("button", encoding="utf-8")

    def test_a_service_waits_until_the_button_is_released(self):
        self.works("on")
        self.assertIn("ears.service", self.off())
        self.assertFalse(self.ears.exists())
        self.assertTrue((self.root / "etc" / "systemd" / "ears.service.d" / closing.DROP_IN).exists())
        self.assertTrue(self.keeper.tick())
        self.assertFalse(self.ears.exists())
        self.mute.unlink()
        self.assertFalse(self.keeper.tick())
        self.assertTrue(self.ears.exists())
        self.assertEqual("idle", self.state())
        self.assertEqual([], list((self.root / "etc" / "systemd").iterdir()))

    def test_guest_mode_twice_with_the_button_forgets_no_service(self):
        for _ in range(2):
            self.works("on")
            self.off()
        self.assertFalse(self.ears.exists())
        self.works("on")
        self.mute.write_text("walle-guest", encoding="utf-8")
        self.off()
        self.assertTrue(self.ears.exists())
        self.assertFalse(self.keeper.tick())


class TestWriters(KeeperCase):
    def test_who_still_writes_into_a_memory_is_named(self):
        memory = self.root / "memories" / "old.md"
        memory.write_text("before", encoding="utf-8")
        camera, self.camera = self.camera, memory
        for words in ((), ("mapped",)):
            with self.subTest(words=words):
                process = self.hold(WRITE, *words)
                text = self.fails("on")
                self.assertTrue(str(process.pid) in text and str(memory) in text, text)
                process.communicate()
                self.works("status")
        self.camera = camera

    def test_who_only_reads_a_memory_is_no_trouble(self):
        self.camera = self.root / "memories" / "old.md"
        self.camera.write_text("before", encoding="utf-8")
        self.hold("import sys; held = open(sys.argv[1]); print('ready', flush=True); sys.stdin.read()")
        self.works("on")

    def test_a_resident_stays_a_resident_after_a_restart_of_the_keeper(self):
        self.works("on")
        code = self.ask(RESIDENT)
        self.keeper.tick()
        self.works("off", "--sender", RESIDENT, "--code", code)
