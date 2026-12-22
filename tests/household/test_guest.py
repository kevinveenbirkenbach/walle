import contextlib
import io
import json
import os
import shutil
import stat
import subprocess
import sys
import tempfile
import time
from datetime import UTC, datetime
from pathlib import Path
from unittest import TestCase, mock, skipUnless

from walle_guest import __main__ as program
from walle_guest import closing, guest, holders

from . import HOME

RESIDENT = "matrix:@nick:example.org"
SETTINGS = """
run_dir = "{root}/run/walle"
boot_file = "{root}/etc/tmpfiles.d/walle-guest.conf"
keep_file = "{root}/var/guest.json"
unit_dir = "{root}/etc/systemd"
devices = ["{root}/dev/video*", "{root}/dev/pcmC*D*c"]
units = ["ears.service"]
memory_dirs = ["{root}/memories"]
residents = ["{resident}"]
"""
SYSTEMCTL = """#!/usr/bin/env python3
import sys
from pathlib import Path
root = Path(sys.argv[0]).parent.parent
running = root / "ears-run"
words = [word for word in sys.argv[1:] if not word.startswith("-")]
closed = any((root / "etc/systemd").glob("ears.service.d/*")) and (root / "run/walle/mute").exists()
if words[0] == "show":
    if words[-1] == "eras.service":
        print("not-found", "inactive")
    else:
        print("loaded", "activating" if words[-1] == "stuck.service" else "active" if running.exists() else "inactive")
if words[0] == "stop":
    running.unlink(missing_ok=True)
if words[0] == "start" and not closed:
    running.touch()
"""
HOLD = "import sys; held = open(sys.argv[1]); print('ready', flush=True); sys.stdin.read()"
HOLD_MAPPED = """
import mmap, os, sys
source = open(sys.argv[1], "rb")
kept = mmap.mmap(source.fileno(), 0, prot=mmap.PROT_READ)
source.close()
os.closerange(3, 9)
print("ready", flush=True)
sys.stdin.read()
"""


class GuestCase(TestCase):
    def setUp(self):
        self.root = Path(self.enterContext(tempfile.TemporaryDirectory()))
        for folder in ("run", "dev", "memories", "bin", "etc/systemd", "proc"):
            (self.root / folder).mkdir(parents=True)
        self.camera = self.root / "dev" / "video0"
        self.camera.write_text("picture", encoding="utf-8")
        self.config = self.root / "guest.toml"
        self.config.write_text(SETTINGS.format(root=self.root, resident=RESIDENT), encoding="utf-8")
        systemctl = self.root / "bin" / "systemctl"
        systemctl.write_text(SYSTEMCTL, encoding="utf-8")
        systemctl.chmod(0o755)
        self.ears = self.root / "ears-run"
        self.ears.touch()
        self.mute = self.root / "run" / "walle" / "mute"
        self.state_file = self.root / "run" / "walle" / "state.json"
        self.enterContext(mock.patch.object(guest, "PROC", self.root / "proc"))
        self.enterContext(mock.patch.object(guest, "PATIENCE", 0.3))
        self.enterContext(mock.patch.object(closing, "SECONDS", 1))

    def call(self, *words, **environ):
        path = f"{self.root / 'bin'}:{os.environ['PATH']}"
        kept = {name: value for name, value in os.environ.items() if not name.startswith("HERMES_")}
        text = io.StringIO()
        with mock.patch.dict(os.environ, {**kept, "PATH": path, **environ}, clear=True), contextlib.redirect_stdout(text), contextlib.redirect_stderr(text):
            try:
                code = program.main(["--config", str(self.config), *words])
            except SystemExit as stop:
                code = stop.code
        self.assertEqual(1, text.getvalue().count("\n"), text.getvalue())
        return code, text.getvalue()

    def works(self, *words, **environ):
        code, text = self.call(*words, **environ)
        self.assertEqual(0, code, text)
        return text

    def fails(self, *words, **environ):
        code, text = self.call(*words, **environ)
        self.assertEqual(1, code, text)
        return text

    def state(self):
        return json.loads(self.state_file.read_text(encoding="utf-8"))["state"]

    def hold(self, program):
        process = subprocess.Popen([sys.executable, "-c", program, str(self.camera)], stdin=subprocess.PIPE, stdout=subprocess.PIPE)
        self.addCleanup(process.stdout.close)
        self.addCleanup(process.communicate)
        process.stdout.readline()
        (self.root / "proc" / str(process.pid)).symlink_to(f"/proc/{process.pid}")
        return process


class TestSwitch(GuestCase):
    def test_on_mutes_and_tells_within_one_second(self):
        command = [sys.executable, "-m", "walle_guest", "--config", str(self.config), "on"]
        began = time.monotonic()
        path = {**os.environ, "PATH": f"{self.root / 'bin'}:{os.environ['PATH']}"}
        process = subprocess.Popen(command, cwd=HOME / "guest-mode", env=path, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
        while not (self.mute.exists() and self.state_file.exists()) and time.monotonic() - began < 1:
            time.sleep(0.01)
        self.assertTrue(self.mute.exists() and self.state_file.exists())
        self.assertEqual("guest", self.state())
        process.wait()

    def test_the_state_has_the_shared_form(self):
        self.works("on")
        content = json.loads(self.state_file.read_text(encoding="utf-8"))
        self.assertEqual({"state", "since", "by"}, set(content))
        since = datetime.fromisoformat(content["since"])
        self.assertLess(abs((datetime.now(UTC) - since).total_seconds()), 60)

    def test_on_and_off_close_and_open_everything(self):
        rights = stat.S_IMODE((self.root / "memories").stat().st_mode)
        self.works("on")
        self.assertFalse(self.ears.exists())
        self.assertFalse((self.root / "memories").stat().st_mode & 0o222)
        self.works("on")
        self.works("status")
        self.works("off", "--sender", RESIDENT)
        self.assertEqual("idle", self.state())
        self.assertFalse(self.mute.exists())
        self.assertTrue(self.ears.exists())
        self.assertEqual(rights, stat.S_IMODE((self.root / "memories").stat().st_mode))
        self.assertEqual([], list((self.root / "etc" / "systemd").iterdir()))

    def test_a_service_that_was_off_before_stays_off(self):
        self.ears.unlink()
        self.works("on")
        self.works("off", "--sender", RESIDENT)
        self.assertFalse(self.ears.exists())

    def test_what_a_corrected_config_adds_opens_again_too(self):
        text = self.config.read_text(encoding="utf-8")
        self.config.write_text(text.replace("/memories", "/missing").replace('["ears.service"]', "[]"), encoding="utf-8")
        self.fails("on")
        self.config.write_text(text, encoding="utf-8")
        self.works("on")
        self.assertFalse(self.ears.exists())
        self.works("off", "--sender", RESIDENT)
        self.assertTrue(self.ears.exists())
        self.assertTrue((self.root / "memories").stat().st_mode & 0o200)

    def test_what_left_the_config_meanwhile_opens_again_too(self):
        self.works("on")
        text = self.config.read_text(encoding="utf-8")
        self.config.write_text(text.replace("/memories", "/bin").replace('["ears.service"]', "[]"), encoding="utf-8")
        self.works("off", "--sender", RESIDENT)
        self.assertTrue(self.ears.exists())
        self.assertTrue((self.root / "memories").stat().st_mode & 0o200)

    def test_a_folder_that_is_gone_keeps_nothing_else_open(self):
        text = self.config.read_text(encoding="utf-8")
        memory = str(self.root / "memories")
        self.config.write_text(text.replace(f'"{memory}"', f'"{self.root / "gone"}", "{memory}"'), encoding="utf-8")
        self.assertIn(str(self.root / "gone"), self.fails("on"))
        self.assertIn(str(self.root / "gone"), self.fails("status"))
        self.assertFalse((self.root / "memories").stat().st_mode & 0o222)
        self.works("off", "--sender", RESIDENT)
        self.assertTrue((self.root / "memories").stat().st_mode & 0o200)
        self.assertTrue(self.ears.exists())

    def test_a_link_among_the_memories_is_an_error(self):
        (self.root / "elsewhere").mkdir()
        link = self.root / "memories" / "more"
        link.symlink_to(self.root / "elsewhere")
        self.assertIn(str(link), self.fails("on"))
        link.unlink()
        self.works("status")
        text = self.config.read_text(encoding="utf-8")
        whole = self.root / "whole"
        whole.symlink_to(self.root / "elsewhere")
        self.config.write_text(text.replace(str(self.root / "memories"), str(whole)), encoding="utf-8")
        self.assertIn(str(whole), self.fails("status"))

    def test_a_service_nobody_knows_is_an_error(self):
        text = self.config.read_text(encoding="utf-8").replace('["ears.service"]', '["eras.service"]')
        self.config.write_text(text, encoding="utf-8")
        self.assertIn("eras.service", self.fails("on"))
        self.assertIn("eras.service", self.fails("status"))
        self.works("off", "--sender", RESIDENT)

    def test_a_service_that_left_the_config_may_start_again(self):
        self.ears.unlink()
        self.works("on")
        self.config.write_text(self.config.read_text(encoding="utf-8").replace('["ears.service"]', "[]"), encoding="utf-8")
        self.works("off", "--sender", RESIDENT)
        self.assertEqual([], list(self.root.rglob("*.service.d")))

    def test_one_stuck_service_does_not_hold_up_the_others(self):
        text = self.config.read_text(encoding="utf-8").replace('["ears.service"]', '["stuck.service", "ears.service"]')
        self.config.write_text(text, encoding="utf-8")
        self.assertIn("stuck.service", self.fails("on"))
        self.assertFalse(self.ears.exists())
        self.fails("off", "--sender", RESIDENT)
        self.assertTrue(self.ears.exists())

    def test_the_mute_button_outlives_guest_mode(self):
        self.mute.parent.mkdir()
        self.mute.write_text("button", encoding="utf-8")
        self.works("on")
        self.works("off", "--sender", RESIDENT)
        self.assertTrue(self.mute.exists())
        self.assertEqual("muted", self.state())

    def test_only_a_resident_ends_it(self):
        self.works("on")
        for sender in ("matrix:@guest:example.org", "voice:@nick:example.org", "@nick:example.org", ""):
            with self.subTest(sender=sender):
                self.assertNotIn("nick", self.fails("off", "--sender", sender))
        self.fails("off")
        self.assertEqual("guest", self.state())
        self.assertTrue(self.mute.exists())

    def test_a_borrowed_name_does_not_help(self):
        self.works("on")
        guest = {"HERMES_SESSION_PLATFORM": "matrix", "HERMES_SESSION_ACTOR_ID": "@guest:example.org"}
        self.fails("off", "--sender", RESIDENT, **guest)
        self.fails("off", "--sender", RESIDENT, HERMES_SESSION_PLATFORM="")
        self.fails("off", "--sender", RESIDENT, HERMES_SESSION_ACTOR_ID="@guest:example.org")
        self.works("off", "--sender", RESIDENT, **{**guest, "HERMES_SESSION_ACTOR_ID": "@nick:example.org"})


class TestRestart(GuestCase):
    def restart(self):
        shutil.rmtree(self.root / "run")
        subprocess.run(["systemd-tmpfiles", "--create", str(self.root / "etc" / "tmpfiles.d" / "walle-guest.conf")], check=False, stderr=subprocess.DEVNULL)

    @skipUnless(shutil.which("systemd-tmpfiles"), "needs systemd-tmpfiles")
    def test_guest_mode_is_still_on(self):
        self.works("on")
        before = self.state_file.read_text(encoding="utf-8")
        self.assertTrue(self.mute.stat().st_mode & stat.S_IWGRP)
        self.restart()
        self.assertTrue(self.mute.stat().st_mode & stat.S_IWGRP)
        self.assertEqual(json.loads(before), json.loads(self.state_file.read_text(encoding="utf-8")))
        self.works("status")
        self.works("off", "--sender", RESIDENT)
        self.assertFalse(self.mute.exists())

    @skipUnless(shutil.which("systemd-tmpfiles"), "needs systemd-tmpfiles")
    def test_after_off_nothing_comes_back(self):
        self.works("on")
        self.works("off", "--sender", RESIDENT)
        self.restart()
        self.assertFalse(self.mute.exists())


class TestStatus(GuestCase):
    def test_a_process_that_holds_the_camera_is_named(self):
        process = self.hold(HOLD)
        self.assertIn(str(process.pid), self.works("status"))
        text = self.fails("on")
        self.assertIn(str(process.pid), text)
        self.assertIn(str(self.camera), text)
        self.assertEqual("guest", self.state())
        self.assertIn(str(process.pid), self.fails("status"))
        process.communicate()
        self.works("status")

    def test_the_whole_machine_is_searched(self):
        process = self.hold(HOLD)
        found, _hidden = holders.scan([str(self.root / "dev" / "*")], Path("/proc"))
        self.assertEqual([process.pid], [holder.pid for holder in found])

    def test_a_process_nobody_can_look_into_is_no_proof(self):
        self.works("on")
        self.hold(HOLD)
        with mock.patch.object(holders, "opened", side_effect=PermissionError):
            self.fails("status")

    def test_a_camera_that_was_pulled_out_or_only_mapped_is_found_too(self):
        for holding in (HOLD, HOLD_MAPPED):
            with self.subTest(holding=holding):
                self.camera.write_text("picture", encoding="utf-8")
                process = self.hold(holding)
                self.camera.unlink()
                self.assertIn(str(process.pid), self.works("status"))

    @skipUnless(os.geteuid() == 0, "needs root to make a device file")
    def test_the_same_device_under_another_name_is_found(self):
        _leader, follower = os.openpty()
        self.addCleanup(os.close, _leader)
        self.addCleanup(os.close, follower)
        other = Path(os.ttyname(follower))
        os.mknod(self.root / "dev" / "video1", stat.S_IFCHR | 0o600, os.stat(other).st_rdev)
        self.camera = other
        process = self.hold(HOLD)
        self.assertIn(str(process.pid), self.works("status"))

    def test_everything_that_opens_again_is_an_error(self):
        steps = {
            "mute": self.mute.unlink,
            "state": lambda: self.state_file.write_text('{"state": "listening", "by": "ears"}', encoding="utf-8"),
            "restart": (self.root / "etc" / "tmpfiles.d" / "walle-guest.conf").unlink,
            "memory": lambda: (self.root / "memories").chmod(0o755),
            "service": self.ears.touch,
        }
        for name, step in steps.items():
            with self.subTest(name=name):
                self.works("on")
                self.works("status")
                step()
                self.fails("status")

    def test_a_folder_that_does_not_exist_is_named(self):
        (self.root / "memories").rmdir()
        self.assertIn(str(self.root / "memories"), self.fails("on"))
        self.assertEqual("guest", self.state())


class TestSettings(GuestCase):
    def test_a_missing_or_open_setting_is_named(self):
        whole = self.config.read_text(encoding="utf-8")
        for line in filter(None, whole.splitlines()):
            name = line.split(" = ")[0]
            for other in ("", f'{name} = ["<set: value>"]', f"{name} = 3"):
                with self.subTest(name=name, other=other):
                    self.config.write_text(whole.replace(line, other), encoding="utf-8")
                    self.assertIn(name, self.fails("status"))

    def test_a_missing_file_is_named(self):
        self.config.unlink()
        self.assertIn(str(self.config), self.fails("on"))
