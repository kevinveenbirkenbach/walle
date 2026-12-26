import contextlib
import fnmatch
import io
import json
import os
import pathlib
import stat
import subprocess
import sys
import threading
import time
import tomllib
from unittest import mock, skipUnless

import yaml
from walle_guest import __main__ as program
from walle_guest import closing, guest, keeper, settings, shared

from . import HOME
from ._case import DeviceFiles, forced
from .stubs import _cloud as cloud
from .test_guest import HOLD, RESIDENT, GuestCase

ACCESS = HOME.parents[2] / "access.yml"
HARMLESS = ("/dev/cec*", "/dev/gpiochip*", "/dev/snd/controlC*", "/dev/snd/pcmC*D*p", "/dev/snd/timer")
NOBODY = 65534
OPEN = "import sys; open(sys.argv[1])"
WRITE = """
import mmap, os, sys
target = open(sys.argv[1], "r+b")
if "mapped" in sys.argv:
    kept = mmap.mmap(target.fileno(), 0)
    target.close()
    os.closerange(3, 9)
if "later" in sys.argv:
    target.close()
    kept = mmap.mmap(os.open(sys.argv[1], os.O_RDWR), 0, prot=mmap.PROT_READ)
    os.closerange(3, 9)
print("ready", flush=True)
sys.stdin.read()
"""


def rights(path):
    return stat.S_IMODE(path.stat().st_mode)


def recorders():
    """
    Returns:
        Path of every device file the box gets, apart from the kinds known to take neither picture nor sound; so a new kind counts until somebody looked at it.
    """
    granted = yaml.safe_load(ACCESS.read_text(encoding="utf-8"))["devices"]
    plain = [device["path"] for device in granted["unix_char"]]
    raw = [f"/dev/bus/usb/001/{number:03}" for number, _device in enumerate(granted["usb"], 2)]
    return [path for path in [*plain, *raw] if not any(fnmatch.fnmatchcase(path, kind) for kind in HARMLESS)]


class KeeperCase(GuestCase):
    def setUp(self):
        super().setUp()
        self.camera.chmod(0o660)
        self.enterContext(mock.patch.dict(os.environ, {"PATH": f"{self.root / 'bin'}:{os.environ['PATH']}"}))
        self.enterContext(mock.patch.object(keeper, "LOOK", 0))
        self.enterContext(contextlib.redirect_stderr(io.StringIO()))
        self.keeper = keeper.Keeper(settings.load(self.config), None)

    def tick(self):
        going = self.keeper.tick()
        if self.keeper.sending:
            self.keeper.sending.join()
        return going

    def told(self):
        return [text for (chat,), text in cloud.sent(self.root) if chat == "matrix:!all:example.org"]

    def crowd(self):
        memories = self.root / "memories"
        with forced(memories):
            for number in range(50):
                os.symlink("/", os.fsencode(memories) + b"/\xff\n%03d" % number + b"x" * 200)


class TestDevices(DeviceFiles, KeeperCase):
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

    @skipUnless(os.geteuid() == 0, "needs root to make a device file")
    def test_the_device_of_a_container_is_closed_and_opens_again(self):
        inside = self.container()
        own, odd, secret = inside / "video0", inside / "video2", self.root / "secret"
        secret.touch(mode=0o640)
        (inside / "video1").symlink_to(secret)
        self.works("on")
        self.assertEqual(0, rights(own))
        own.chmod(0o660)
        self.assertIn(f"/40/root{self.root}/dev/video0", self.fails("status"))
        self.tick()
        self.assertEqual(0, rights(own))
        self.off()
        self.assertEqual((0o660, 0o660, 0o640), (rights(odd), rights(own), rights(secret)))

    @skipUnless(os.geteuid() == 0, "needs root to make a device file")
    def test_a_file_behind_a_swapped_folder_of_a_container_keeps_its_rights(self):
        inside, secrets = self.container(), self.secrets("video0")
        self.swap_after_the_look(inside, secrets)
        said = self.fails("on")
        self.assertEqual((0, 0o640), (rights(self.camera), rights(secrets / "video0")))
        self.assertIn(f"/40/root{self.root}/dev/video0", said)

    def test_a_restart_closes_the_devices_before_anything_else(self):
        self.works("on")
        self.camera.chmod(0o660)
        self.works("keep", "--once")
        self.assertEqual(0, rights(self.camera))
        self.off()
        self.assertEqual(0o660, rights(self.camera))
        self.works("keep", "--once")
        self.assertEqual(0o660, rights(self.camera))

    def test_a_device_nobody_opens_again_is_named(self):
        self.camera.chmod(0)
        self.works("on")
        self.assertIn(str(self.camera), self.fails("off", "--sender", RESIDENT, "--code", self.ask(RESIDENT)))
        self.assertFalse(self.mute.exists())


class TestTerminals(DeviceFiles, KeeperCase):
    def setUp(self):
        super().setUp()
        self.own, self.foreign = self.terminal(), self.terminal()
        self.before = rights(self.own)
        self.link = self.root / "dev" / self.own.name
        self.link.symlink_to(self.own)
        patterns = json.dumps([str(self.link), str(self.link.with_name(self.foreign.name))])
        lines = self.config.read_text(encoding="utf-8").splitlines()
        self.config.write_text("\n".join(f"devices = {patterns}" if line.startswith("devices") else line for line in lines), encoding="utf-8")

    def test_a_device_only_a_container_has_keeps_its_rights(self):
        room = self.root / "room"
        inside = pathlib.Path(f"{room}{self.root}") / "dev"
        inside.parent.mkdir(parents=True)
        inside.symlink_to(self.foreign.parent)
        self.rooms(room)
        self.works("on")
        self.assertEqual((0, self.before), (rights(self.own), rights(self.foreign)))
        self.off()
        self.assertEqual((self.before, self.before), (rights(self.own), rights(self.foreign)))

    def test_another_device_behind_a_swapped_link_keeps_its_rights(self):
        self.swap_after_the_look(self.link, self.foreign)
        said = self.fails("on")
        self.assertEqual(self.before, rights(self.foreign))
        self.assertIn(str(self.link), said)

    def test_a_file_behind_a_swapped_folder_keeps_its_rights(self):
        secrets = self.secrets(self.own.name)
        self.swap_after_the_look(self.link.parent, secrets)
        said = self.fails("on")
        self.assertEqual(0o640, rights(secrets / self.own.name))
        self.assertIn(str(self.link), said)

    def test_a_file_behind_a_swapped_file_keeps_its_rights(self):
        self.link.unlink()
        self.link.touch()
        secrets = self.secrets("plan")
        self.swap_after_the_look(self.link, secrets / "plan")
        said = self.fails("on")
        self.assertEqual(0o640, rights(secrets / "plan"))
        self.assertIn(str(self.link), said)

    def test_a_closed_file_behind_a_swapped_folder_does_not_open(self):
        secrets = self.secrets(self.own.name)
        (secrets / self.own.name).chmod(0)
        self.works("on")
        self.swap(self.link.parent, secrets)
        self.call("off", "--sender", RESIDENT, "--code", self.ask(RESIDENT))
        self.assertEqual(0, rights(secrets / self.own.name))


class TestNeighbour(KeeperCase):
    def setUp(self):
        super().setUp()
        self.enterContext(mock.patch.object(guest, "PATIENCE", 10))
        self.mute.parent.mkdir()
        self.closes = []
        over = threading.Event()
        neighbour = threading.Thread(target=self.obey, args=(over,))
        neighbour.start()
        self.addCleanup(neighbour.join)
        self.addCleanup(over.set)

    def obey(self, over):
        """
        Args:
            over: event that ends this stand-in for a service that closes its devices as long as the shared files forbid them.
        """
        while not over.wait(0.02):
            forbidden = self.mute.exists() or (self.state_file.exists() and self.state() == "guest")
            for device in self.closes:
                device.chmod(0 if forbidden else 0o660)

    def camera_reaches(self, wanted):
        end = time.monotonic() + 10
        while rights(self.camera) != wanted and time.monotonic() < end:
            time.sleep(0.01)
        self.assertEqual(wanted, rights(self.camera))

    def test_a_muted_device_that_another_service_closed_is_no_trouble(self):
        self.closes.append(self.camera)
        self.mute.touch()
        self.camera_reaches(0)
        self.works("on")
        self.assertIn(str(self.camera), self.off())
        self.assertEqual(0, rights(self.camera))
        self.mute.unlink()
        self.camera_reaches(0o660)

    def test_a_new_device_that_another_service_closed_first_is_no_trouble(self):
        self.works("on")
        late = self.root / "dev" / "video1"
        late.touch(mode=0)
        self.closes.append(late)
        self.off()
        self.assertEqual((0o660, 0o660), (rights(late), rights(self.camera)))


class TestTemplate(KeeperCase):
    def setUp(self):
        super().setUp()
        patterns = tomllib.loads((HOME / "walle-privacy-switch" / "guest.example.toml").read_text(encoding="utf-8"))["devices"]
        lines = self.config.read_text(encoding="utf-8").splitlines()
        moved = json.dumps([f"{self.root}{pattern}" for pattern in patterns])
        self.config.write_text("\n".join(f"devices = {moved}" if line.startswith("devices") else line for line in lines), encoding="utf-8")
        self.nodes = [pathlib.Path(f"{self.root}{path}") for path in recorders()]
        for node in self.nodes:
            node.parent.mkdir(parents=True, exist_ok=True)
            node.write_text("sound", encoding="utf-8")
            node.chmod(0o660)

    def test_everything_in_the_box_that_records_closes_and_opens_again(self):
        self.works("on")
        self.assertEqual([0] * len(self.nodes), list(map(rights, self.nodes)))
        for node in self.nodes:
            with self.subTest(node=node):
                node.chmod(0o660)
                self.assertIn(str(node), self.fails("status"))
                node.chmod(0)
        self.off()
        self.assertEqual([0o660] * len(self.nodes), list(map(rights, self.nodes)))

    def test_who_holds_any_of_them_is_named(self):
        for node in self.nodes:
            with self.subTest(node=node):
                self.camera = node
                process = self.hold(HOLD)
                self.assertIn(str(process.pid), self.works("status"))
                process.communicate()


class TestBrokenConfig(KeeperCase):
    def setUp(self):
        super().setUp()
        self.last = ("--last", str(self.root / "var" / "settings.toml"))

    def spoil(self):
        lines = self.config.read_text(encoding="utf-8").splitlines()
        self.config.write_text("\n".join(line for line in lines if not line.startswith("household")), encoding="utf-8")

    def test_guest_mode_stays_tight_with_the_settings_it_began_with(self):
        self.works("on")
        self.spoil()
        self.camera.chmod(0o660)
        self.works("keep", "--once", *self.last)
        self.assertEqual(0, rights(self.camera))

    def test_the_household_hears_of_it(self):
        self.works("on")
        self.spoil()
        self.crowd()
        options = program.parser().parse_args(["--config", str(self.config), "keep", *self.last])
        options.config = self.config
        found, trouble = program.usable(options)
        self.keeper = keeper.Keeper(found, trouble)
        self.tick()
        (text,) = self.told()
        self.assertIn("household", text)

    def test_without_older_settings_it_is_an_error(self):
        self.spoil()
        self.assertIn("household", self.fails("keep", *self.last))
        self.assertIn("household", self.fails("keep"))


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
            self.tick()
        (text,) = self.told()
        self.assertIn("ears.service", text)

    def test_no_name_in_a_memory_folder_silences_the_warning(self):
        self.works("on")
        self.ears.touch()
        self.crowd()
        self.tick()
        (text,) = self.told()
        self.assertIn("ears.service", text)
        self.assertTrue(text.isprintable())
        self.assertLess(len(text), 4000)

    def test_what_the_chat_did_not_take_is_told_later(self):
        self.works("on")
        self.ears.touch()
        (self.root / "silent").touch()
        self.tick()
        (self.root / "silent").unlink()
        self.tick()
        self.assertEqual(1, len(self.told()))

    def test_a_chat_that_answers_with_broken_text_has_the_message(self):
        self.works("on")
        self.ears.touch()
        (self.root / "garbled").touch()
        self.tick()
        self.tick()
        self.assertEqual(1, len(self.told()))

    def test_a_chat_that_hangs_keeps_no_device_open(self):
        self.works("on")
        self.ears.touch()
        (self.root / "slow").touch()
        begin = time.monotonic()
        self.keeper.tick()
        self.camera.chmod(0o660)
        self.keeper.tick()
        self.assertEqual(0, rights(self.camera))
        self.assertLess(time.monotonic() - begin, 2)
        self.keeper.sending.join()
        self.assertEqual(1, len(self.told()))

    def test_a_memory_that_appears_while_the_folder_closes_opens_again(self):
        new, lock = self.root / "memories" / "new.md", closing.lock

        def late(found):
            new.touch(mode=0o640)
            return lock(found)

        with mock.patch.object(closing, "lock", late):
            self.works("on")
        self.assertFalse(rights(new) & 0o222)
        self.off()
        self.assertEqual(0o640, rights(new))

    def test_a_new_memory_file_is_closed_and_opens_again(self):
        self.works("on")
        new = self.root / "memories" / "new.md"
        with forced(new.parent):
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


class TestLateButton(KeeperCase):
    def test_a_button_pressed_during_guest_mode_outlives_a_restart(self):
        self.works("on")
        self.mute.write_text("button", encoding="utf-8")
        self.tick()
        self.assertIn("button", (self.root / "etc" / "tmpfiles.d" / "walle-guest.conf").read_text(encoding="utf-8"))
        self.assertIn("ears.service", self.off())
        self.assertFalse(self.ears.exists())

    def test_a_button_service_that_comes_a_moment_later_keeps_the_others_closed(self):
        self.works("on")
        opened = shared.open_ears

        def pressed(found):
            opened(found)
            threading.Timer(0.3, self.mute.touch).start()

        with mock.patch.object(shared, "open_ears", pressed), mock.patch.object(guest, "GRACE", 2):
            self.assertIn("ears.service", self.off())
        self.assertFalse(self.ears.exists())
        self.assertEqual("muted", self.state())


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
        for words in ((), ("mapped",), ("later",)):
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
