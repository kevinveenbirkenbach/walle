import contextlib
import io
import json
import os
import re
import shutil
import stat
import subprocess
import sys
import tempfile
import time
from datetime import UTC, datetime
from pathlib import Path
from unittest import TestCase, mock, skipUnless

from walle_common import Trouble
from walle_guest import __main__ as program
from walle_guest import closing, guest, holders, proof

from . import HOME, cloud
from .case import forced, tmpfiles_work

RESIDENT = "matrix:@nick:example.org"
OTHER = "matrix:@robin:example.org"
CODE = re.compile(r"\b\d{6}\b")
SETTINGS = """
run_dir = "{root}/run/walle"
boot_file = "{root}/etc/tmpfiles.d/walle-guest.conf"
keep_file = "{root}/var/guest.json"
unit_dir = "{root}/etc/systemd"
devices = ["{root}/dev/video*", "{root}/dev/pcmC*D*c"]
units = ["ears.service"]
memory_dirs = ["{root}/memories"]
tell = ["{tell}"]
keeper = "keeper.service"
household = "matrix:!all:example.org"
code_text = "The code is {{code}}."
[residents]
"{resident}" = "matrix:!nick:example.org"
"{other}" = "matrix:!robin:example.org"
"""
SYSTEMCTL = """#!/usr/bin/env python3
import sys
from pathlib import Path
root = Path(sys.argv[0]).parent.parent
words = [word for word in sys.argv[1:] if not word.startswith("-")]
running = root / (words[-1].removesuffix(".service") + "-run")
closed = any((root / "etc/systemd").glob(f"{words[-1]}.d/*")) and (root / "run/walle/mute").exists()
if words[0] == "show":
    if words[-1] == "eras.service":
        print("not-found", "inactive")
    else:
        print("loaded", "activating" if words[-1] == "stuck.service" else "active" if running.exists() else "inactive")
if words[0] == "stop":
    running.unlink(missing_ok=True)
if words[0] in ("start", "restart") and not closed:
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


OWN = f'"{RESIDENT}" = "matrix:!nick:example.org"\n'
WRONG_RESIDENTS = (
    "",
    f'"{RESIDENT}" = 3',
    f'"{RESIDENT}" = ["x"]',
    f'"{RESIDENT}" = "<set: platform:id>"',
    f'"{RESIDENT}" = "nick"',
    '"nick" = "matrix:!nick:example.org"',
    f'"{RESIDENT}" = "matrix:!all:example.org"',
    f'{OWN}"{OTHER}" = "matrix:!nick:example.org"',
)


class GuestCase(TestCase):
    def setUp(self):
        self.root = Path(self.enterContext(tempfile.TemporaryDirectory()))
        for folder in ("run", "dev", "memories", "bin", "etc/systemd", "proc"):
            (self.root / folder).mkdir(parents=True)
        self.camera = self.root / "dev" / "video0"
        self.camera.write_text("picture", encoding="utf-8")
        self.config = self.root / "guest.toml"
        words = {"root": self.root, "resident": RESIDENT, "other": OTHER, "tell": cloud.new_chat(self.root)}
        self.config.write_text(SETTINGS.format(**words), encoding="utf-8")
        systemctl = self.root / "bin" / "systemctl"
        systemctl.write_text(SYSTEMCTL, encoding="utf-8")
        systemctl.chmod(0o755)
        self.ears = self.root / "ears-run"
        self.ears.touch()
        self.mute = self.root / "run" / "walle" / "mute"
        self.state_file = self.root / "run" / "walle" / "state.json"
        self.enterContext(mock.patch.object(guest, "PROC", self.root / "proc"))
        self.enterContext(mock.patch.object(guest, "PATIENCE", 0.3))
        self.enterContext(mock.patch.object(guest, "GRACE", 0))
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

    def ask(self, sender):
        """
        Args:
            sender: chat id of who asks to end guest mode.

        Returns:
            The code that went to the own chat of that resident.
        """
        text = self.fails("off", "--sender", sender)
        self.assertNotRegex(text, CODE)
        return CODE.search(cloud.sent(self.root)[-1][1])[0]

    def off(self, **environ):
        return self.works("off", "--sender", RESIDENT, "--code", self.ask(RESIDENT), **environ)

    def state(self):
        return json.loads(self.state_file.read_text(encoding="utf-8"))["state"]

    def hold(self, program, *words):
        with forced(self.camera):
            process = subprocess.Popen([sys.executable, "-c", program, str(self.camera), *words], stdin=subprocess.PIPE, stdout=subprocess.PIPE)
            self.addCleanup(process.stdout.close)
            self.addCleanup(process.communicate)
            process.stdout.readline()
        (self.root / "proc" / str(process.pid)).symlink_to(f"/proc/{process.pid}")
        return process


class TestSwitch(GuestCase):
    def test_on_mutes_and_tells_within_one_second(self):
        command = [sys.executable, "-m", "walle_guest", "--config", str(self.config), "on"]
        began = time.monotonic()
        path = {**os.environ, "PATH": f"{self.root / 'bin'}:{os.environ['PATH']}", "PYTHONPATH": str(HOME / "daily-life")}
        process = subprocess.Popen(command, cwd=HOME / "walle-privacy-switch", env=path, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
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
        self.off()
        self.assertEqual("idle", self.state())
        self.assertFalse(self.mute.exists())
        self.assertTrue(self.ears.exists())
        self.assertEqual(rights, stat.S_IMODE((self.root / "memories").stat().st_mode))
        self.assertEqual([], list((self.root / "etc" / "systemd").iterdir()))

    def test_a_service_that_was_off_before_stays_off(self):
        self.ears.unlink()
        self.works("on")
        self.off()
        self.assertFalse(self.ears.exists())

    def test_what_a_corrected_config_adds_opens_again_too(self):
        text = self.config.read_text(encoding="utf-8")
        self.config.write_text(text.replace("/memories", "/missing").replace('["ears.service"]', "[]"), encoding="utf-8")
        self.fails("on")
        self.config.write_text(text, encoding="utf-8")
        self.works("on")
        self.assertFalse(self.ears.exists())
        self.off()
        self.assertTrue(self.ears.exists())
        self.assertTrue((self.root / "memories").stat().st_mode & 0o200)

    def test_what_left_the_config_meanwhile_opens_again_too(self):
        self.works("on")
        text = self.config.read_text(encoding="utf-8")
        self.config.write_text(text.replace("/memories", "/bin").replace('["ears.service"]', "[]"), encoding="utf-8")
        self.off()
        self.assertTrue(self.ears.exists())
        self.assertTrue((self.root / "memories").stat().st_mode & 0o200)

    def test_a_folder_that_is_gone_keeps_nothing_else_open(self):
        text = self.config.read_text(encoding="utf-8")
        memory = str(self.root / "memories")
        self.config.write_text(text.replace(f'"{memory}"', f'"{self.root / "gone"}", "{memory}"'), encoding="utf-8")
        self.assertIn(str(self.root / "gone"), self.fails("on"))
        self.assertIn(str(self.root / "gone"), self.fails("status"))
        self.assertFalse((self.root / "memories").stat().st_mode & 0o222)
        self.off()
        self.assertTrue((self.root / "memories").stat().st_mode & 0o200)
        self.assertTrue(self.ears.exists())

    def test_a_link_among_the_memories_is_an_error(self):
        (self.root / "elsewhere").mkdir()
        link = self.root / "memories" / "more"
        link.symlink_to(self.root / "elsewhere")
        self.assertIn(str(link), self.fails("on"))
        with forced(link.parent):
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
        self.off()

    def test_a_service_that_left_the_config_may_start_again(self):
        self.ears.unlink()
        self.works("on")
        self.config.write_text(self.config.read_text(encoding="utf-8").replace('["ears.service"]', "[]"), encoding="utf-8")
        self.off()
        self.assertEqual([], list(self.root.rglob("*.service.d")))

    def test_one_stuck_service_does_not_hold_up_the_others(self):
        text = self.config.read_text(encoding="utf-8").replace('["ears.service"]', '["stuck.service", "ears.service"]')
        self.config.write_text(text, encoding="utf-8")
        self.assertIn("stuck.service", self.fails("on"))
        self.assertFalse(self.ears.exists())
        self.fails("off", "--sender", RESIDENT, "--code", self.ask(RESIDENT))
        self.assertTrue(self.ears.exists())

    def test_the_mute_button_outlives_guest_mode(self):
        self.mute.parent.mkdir()
        self.mute.write_text("button", encoding="utf-8")
        self.works("on")
        self.off()
        self.assertTrue(self.mute.exists())
        self.assertEqual("muted", self.state())

    def test_only_a_resident_ends_it(self):
        self.works("on")
        for sender in ("matrix:@guest:example.org", "voice:@nick:example.org", "@nick:example.org", ""):
            with self.subTest(sender=sender):
                self.assertNotIn("nick", self.fails("off", "--sender", sender))
                self.fails("off", "--sender", sender, "--code", "000000")
        self.fails("off")
        self.assertEqual([], cloud.sent(self.root))
        self.assertEqual("guest", self.state())
        self.assertTrue(self.mute.exists())


class TestCode(GuestCase):
    def setUp(self):
        super().setUp()
        self.works("on")

    def still_on(self, *words, **environ):
        self.fails("off", *words, **environ)
        self.assertEqual("guest", self.state())
        self.assertTrue(self.mute.exists())

    def test_the_name_of_a_resident_proves_nothing(self):
        self.still_on("--sender", RESIDENT)
        for code in ("", "\udcff\udcfe"):
            self.still_on("--sender", RESIDENT, "--code", code)
        session = {"HERMES_SESSION_PLATFORM": "matrix", "HERMES_SESSION_ACTOR_ID": "@nick:example.org"}
        self.still_on("--sender", RESIDENT, "--code", "1", **session)

    def test_the_code_goes_to_the_own_chat_only(self):
        code = self.ask(RESIDENT)
        ((words, text),) = cloud.sent(self.root)
        self.assertEqual(["matrix:!nick:example.org"], words)
        self.assertIn(code, text)
        self.works("off", "--sender", RESIDENT, "--code", code)
        self.assertEqual("idle", self.state())

    def test_a_code_of_somebody_else_does_not_fit(self):
        code = self.ask(OTHER)
        self.still_on("--sender", RESIDENT, "--code", code)
        self.works("off", "--sender", OTHER, "--code", code)

    def test_a_code_does_not_last(self):
        code = self.ask(RESIDENT)
        for seconds in (proof.LIFE + 1, -5):
            with self.subTest(seconds=seconds), mock.patch.object(proof.time, "time", return_value=time.time() + seconds):
                self.still_on("--sender", RESIDENT, "--code", code)
        self.works("off", "--sender", RESIDENT, "--code", code)
        self.works("on")
        self.still_on("--sender", RESIDENT, "--code", code)

    def test_nobody_guesses_for_long(self):
        code = self.ask(RESIDENT)
        wrong = f"{(int(code) + 1) % 10**6:06}"
        for _ in range(proof.TRIES):
            self.still_on("--sender", RESIDENT, "--code", wrong)
        self.still_on("--sender", RESIDENT, "--code", code)
        self.still_on("--sender", RESIDENT)
        self.assertEqual(1, len(cloud.sent(self.root)))
        with mock.patch.object(proof, "PAUSE", 0):
            self.works("off", "--sender", RESIDENT, "--code", self.ask(RESIDENT))

    def test_without_the_chat_guest_mode_stays(self):
        (self.root / "silent").touch()
        self.still_on("--sender", RESIDENT)
        (self.root / "silent").unlink()
        self.off()

    def test_a_damaged_code_file_locks_nobody_in(self):
        for text in ("[", "[1]", json.dumps({RESIDENT: {}}), json.dumps({RESIDENT: 3})):
            with self.subTest(text=text):
                self.works("on")
                (self.root / "var" / "code.json").write_text(text, encoding="utf-8")
                self.off()

    def test_a_message_that_fails_late_takes_no_newer_code_away(self):
        texts = []

        def late(_command, _chat, text):
            texts.append(text)
            if len(texts) == 1:
                with mock.patch.object(proof, "PAUSE", 0):
                    self.fails("off", "--sender", RESIDENT)
                raise Trouble("The chat is late.")

        with mock.patch.object(proof, "tell", late):
            self.fails("off", "--sender", RESIDENT)
        self.works("off", "--sender", RESIDENT, "--code", CODE.search(texts[1])[0])


class TestRestart(GuestCase):
    def restart(self):
        shutil.rmtree(self.root / "run")
        subprocess.run(["systemd-tmpfiles", "--create", str(self.root / "etc" / "tmpfiles.d" / "walle-guest.conf")], check=False, stderr=subprocess.DEVNULL)

    @skipUnless(tmpfiles_work(), "needs a systemd-tmpfiles that may write here")
    def test_guest_mode_is_still_on(self):
        self.works("on")
        before = self.state_file.read_text(encoding="utf-8")
        self.assertTrue(self.mute.stat().st_mode & stat.S_IWGRP)
        self.restart()
        self.assertTrue(self.mute.stat().st_mode & stat.S_IWGRP)
        self.assertEqual(json.loads(before), json.loads(self.state_file.read_text(encoding="utf-8")))
        self.works("status")
        self.off()
        self.assertFalse(self.mute.exists())

    @skipUnless(tmpfiles_work(), "needs a systemd-tmpfiles that may write here")
    def test_after_off_nothing_comes_back(self):
        self.works("on")
        self.off()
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

    def test_a_file_nobody_can_look_at_hides_nothing(self):
        (self.root / "dev" / "video8").symlink_to(self.root / "dev" / "gone")
        handles = self.root / "proc" / "7" / "task" / "7" / "fd"
        handles.mkdir(parents=True)
        for name, text in (("comm", "odd"), ("task/7/maps", "")):
            (self.root / "proc" / "7" / name).write_text(text, encoding="utf-8")
        (handles / "3").symlink_to(handles / "3")
        self.works("on")
        self.works("status")
        process = self.hold(HOLD)
        self.assertIn(str(process.pid), self.fails("status"))

    def test_the_whole_machine_is_searched(self):
        process = self.hold(HOLD)
        found, _hidden = holders.scan([str(self.root / "dev" / "*")], Path("/proc"), {})
        self.assertEqual([process.pid], [holder.pid for holder in found])

    def test_a_process_nobody_can_look_into_is_no_proof(self):
        self.hold(HOLD)
        self.fails("on")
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
        for line in filter(None, whole.split("[residents]")[0].splitlines()):
            name = line.split(" = ")[0]
            for other in ("", f'{name} = ["<set: value>"]', f"{name} = 3"):
                with self.subTest(name=name, other=other):
                    self.config.write_text(whole.replace(line, other), encoding="utf-8")
                    self.assertIn(name, self.fails("status"))

    def test_every_resident_needs_an_own_chat(self):
        whole, _residents = self.config.read_text(encoding="utf-8").split("[residents]")
        self.config.write_text(f"{whole}[residents]\n{OWN}", encoding="utf-8")
        self.works("status")
        for lines in WRONG_RESIDENTS:
            with self.subTest(lines=lines):
                self.config.write_text(f"{whole}[residents]\n{lines}\n", encoding="utf-8")
                self.fails("status")
        self.config.write_text(f"residents = 3\n{whole}", encoding="utf-8")
        self.fails("status")

    def test_a_missing_file_is_named(self):
        self.config.unlink()
        self.assertIn(str(self.config), self.fails("on"))
