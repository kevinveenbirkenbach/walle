import argparse
import json
import os
import re
import signal
import socket
import stat
import subprocess
import sys
import tempfile
import time
import tomllib
import unittest.mock
from pathlib import Path

from walle_common import tell
from walle_orders import __main__ as orders

from . import HOME
from ._case import ProgramCase
from .test_guest import HOLD, GuestCase

INSTALL = HOME / "daily-life" / "install.sh"
SECRET = ("daily-life.env", "daily-life.toml", "walle-guest.toml")
CHAT = "matrix:!nick:example.org"
DOCKER = """#!/bin/sh
[ "$1 $2 $3 $4 $5" = "exec -i --user hermes hermes" ] || exit 9
shift 5
exec "$@"
"""
HERMES = """#!/bin/sh
for last; do :; done
file="${last#MEDIA:}"
{ echo "$@"; cat "$file"; echo; echo "$file"; } >"$OUT"
"""
SLOW_HERMES = """#!/bin/sh
read -r _ _ _ shell _ <"/proc/$PPID/stat"
echo "$shell" >"$OUT.new"
mv "$OUT.new" "$OUT"
sleep 2
"""
ENOUGH = 65536
NOWHERE = "/nowhere/settings.toml"
GUESTS = b'{"order": "guests"}\n'
WRONG_ORDERS = {
    "nothing": b"",
    "no JSON": b"Therapy",
    "no UTF-8": b'{"order": "shopping", "thing": "Therapy\xff"}',
    "no object": b'["Therapy"]',
    "unknown order": b'{"order": "Therapy"}',
    "no order": b'{"thing": "Therapy"}',
    "no thing": b'{"order": "shopping"}',
    "thing that is no text": b'{"order": "shopping", "thing": ["Therapy"]}',
    "more than a thing": b'{"order": "shopping", "thing": "Therapy", "count": 2}',
    "more than guests": b'{"order": "guests", "thing": "Therapy"}',
    "key twice": b'{"order": "shopping", "thing": "milk", "thing": "Therapy"}',
    "order twice": GUESTS + GUESTS,
    "control character": b'{"order": "shopping", "thing": "Ther\x07apy"}',
    "hidden control character": b'{"order": "shopping", "thing": "Therapy\\u0000"}',
    "hidden new line": b'{"order": "shopping", "thing": "Therapy\\nmilk"}',
    "control character between the words": b'{"order":\t"guests"}',
    "too many bytes": b'{"order": "guests"' + b" " * 500 + b"}",
    "too many letters": b'{"order": "shopping", "thing": "' + b"Therapy" * 15 + b'"}',
}


def install(*arguments):
    return subprocess.run(["bash", str(INSTALL), *arguments], capture_output=True, text=True, check=False)


def wish(thing):
    return json.dumps({"order": "shopping", "thing": thing}, ensure_ascii=False).encode() + b"\n"


def start(words, folders):
    """
    Args:
        words: words behind python.
        folders: where the packages lie.

    Returns:
        The process with a connection as its input, and the other end of that connection.
    """
    here, there = socket.socketpair()
    environ = {**os.environ, "PYTHONPATH": ":".join(map(str, folders))}
    with there:
        return subprocess.Popen([sys.executable, *words], env=environ, stdin=there, stdout=subprocess.PIPE, stderr=subprocess.STDOUT), here


def finish(process, here):
    """
    Args:
        process: the process of start.
        here: our end of its connection.

    Returns:
        The answer, and what the process printed.
    """
    with here, here.makefile(encoding="utf-8") as answer:
        content = json.load(answer)
    return content, process.communicate()[0]


class TestInstall(unittest.TestCase):
    def setUp(self):
        self.root = Path(self.enterContext(tempfile.TemporaryDirectory()))

    def test_both_commands_start_and_the_settings_are_closed(self):
        self.assertEqual(0, install(str(self.root)).returncode)
        for name in ("daily-life", "walle-guest"):
            done = subprocess.run([self.root / "usr/local/bin" / name, "--help"], cwd=self.root, capture_output=True, text=True, check=False)
            self.assertEqual(0, done.returncode, done.stderr)
        for name in SECRET:
            self.assertEqual(0o600, stat.S_IMODE((self.root / "etc/walle" / name).stat().st_mode))

    def test_the_keeper_starts_with_the_box(self):
        self.assertEqual(0, install(str(self.root)).returncode)
        link = self.root / "etc/systemd/system/sysinit.target.wants/walle-guest.service"
        self.assertIn("ExecStart=", link.read_text(encoding="utf-8"))

    def test_the_socket_leads_to_a_program_that_answers(self):
        self.assertEqual(0, install(str(self.root)).returncode)
        door = (self.root / "etc/systemd/system/sockets.target.wants/walle-orders.socket").resolve(strict=True)
        service = door.with_name(f"{door.stem}@.service").read_text(encoding="utf-8")
        command = re.search(r"^ExecStart=(.*)$", service, re.MULTILINE)[1].replace("/etc/walle", f"{self.root}/etc/walle")
        process, here = start(command.split()[1:], [self.root / "usr/local/lib/walle"])
        here.sendall(wish("milk"))
        here.shutdown(socket.SHUT_WR)
        answer, _printed = finish(process, here)
        self.assertFalse(answer["done"])
        self.assertIn("daily-life.toml", answer["why"])

    def test_other_services_still_reach_their_own_settings(self):
        install(str(self.root))
        self.assertEqual(0o755, stat.S_IMODE((self.root / "etc/walle").stat().st_mode))

    def test_a_second_run_keeps_the_settings_and_drops_old_code(self):
        install(str(self.root))
        settings = self.root / "etc/walle/daily-life.toml"
        settings.write_text("mine", encoding="utf-8")
        old = self.root / "usr/local/lib/walle/daily_life/old.py"
        old.touch()
        self.assertEqual(0, install(str(self.root)).returncode)
        self.assertEqual("mine", settings.read_text(encoding="utf-8"))
        self.assertFalse(old.exists())

    def test_code_from_the_current_folder_never_runs(self):
        install(str(self.root))
        trap = self.root / "json.py"
        trap.write_text("open('trapped', 'w').close()", encoding="utf-8")
        subprocess.run([self.root / "usr/local/bin/daily-life", "--help"], cwd=self.root, capture_output=True, check=False)
        self.assertFalse((self.root / "trapped").exists())

    def test_the_installer_ignores_code_in_the_current_folder(self):
        (self.root / "tomllib.py").write_text("open('trapped', 'w').close()", encoding="utf-8")
        subprocess.run(["bash", str(INSTALL), str(self.root)], cwd=self.root, capture_output=True, check=False)
        self.assertFalse((self.root / "trapped").exists())

    def test_a_missing_root_is_an_error(self):
        self.assertEqual(1, install().returncode)
        self.assertEqual(1, install(str(self.root / "nowhere")).returncode)


class TestAttach(unittest.TestCase):
    def setUp(self):
        self.root = Path(self.enterContext(tempfile.TemporaryDirectory()))
        self.assertEqual(0, install(str(self.root)).returncode)
        self.lib = self.root / "usr/local/lib/walle"
        self.inside, self.programs, self.out = (self.root / name for name in ("inside", "programs", "out"))
        self.inside.mkdir()
        self.programs.mkdir()
        self.play("docker", DOCKER)
        self.play("hermes", HERMES)
        environ = {"PATH": f"{self.programs}:{os.environ['PATH']}", "TMPDIR": str(self.inside), "OUT": str(self.out)}
        self.enterContext(unittest.mock.patch.dict(os.environ, environ))

    def play(self, name, text):
        program = self.programs / name
        program.write_text(text, encoding="utf-8")
        program.chmod(0o755)

    def run_with(self, text, *command):
        return subprocess.run(command, input=text, capture_output=True, text=True, check=False).returncode

    def attach(self, text, *words):
        return self.run_with(text, self.lib / "attach.sh", *words)

    def delivered(self):
        """
        Returns:
            The words Hermes was called with, the text in the file and the path of the file.
        """
        return self.out.read_text(encoding="utf-8").splitlines()

    def waits_for(self, holds):
        end = time.monotonic() + 10
        while not holds() and time.monotonic() < end:
            time.sleep(0.02)
        self.assertTrue(holds())

    def test_the_text_travels_as_a_file_and_leaves_nothing_behind(self):
        self.assertEqual(0, self.attach("Therapy", "hermes", CHAT))
        words, text, kept = self.delivered()
        self.assertNotIn("Therapy", words)
        self.assertIn(f"--to {CHAT}", words)
        self.assertEqual("Therapy", text)
        self.assertFalse(Path(kept).exists())
        self.assertEqual([], list(self.inside.iterdir()))

    def test_both_templates_send_a_file(self):
        for name in ("daily-life.toml", "walle-guest.toml"):
            with self.subTest(name=name):
                words = tomllib.loads((self.root / "etc/walle" / name).read_text(encoding="utf-8"))["tell"]
                tell([f"{self.root}{word}" if word.startswith("/") else word for word in words], CHAT, "Therapy")
                words, text, _kept = self.delivered()
                self.assertNotIn("Therapy", words)
                self.assertEqual("Therapy", text)

    def test_a_message_that_does_not_go_out_is_an_error(self):
        self.assertNotEqual(0, self.attach("", "hermes", CHAT))
        self.assertNotEqual(0, self.attach("Therapy", "hermes"))
        self.play("hermes", "#!/bin/sh\nexit 1\n")
        self.assertNotEqual(0, self.attach("Therapy", "hermes", CHAT))
        self.assertEqual([], list(self.inside.iterdir()))

    def test_a_chat_that_hangs_keeps_nothing(self):
        self.play("hermes", "#!/bin/sh\nexec sleep 60\n")
        began = time.monotonic()
        self.assertNotEqual(0, self.run_with("Therapy", "sh", self.lib / "post.sh", CHAT, "1"))
        self.assertLess(time.monotonic() - began, 30)
        self.assertEqual([], list(self.inside.iterdir()))

    def test_whoever_is_killed_nothing_stays_behind(self):
        self.play("hermes", SLOW_HERMES)
        post = ("sh", self.lib / "post.sh", CHAT, "60")
        for name, command in {"caller": (self.lib / "attach.sh", "hermes", CHAT), "first shell": post, "sending shell": post}.items():
            with self.subTest(name=name), subprocess.Popen(command, stdin=subprocess.PIPE, stderr=subprocess.DEVNULL) as process:
                process.stdin.write(b"Therapy")
                process.stdin.close()
                self.waits_for(self.out.exists)
                self.assertEqual(["walle.txt"], [path.name for path in self.inside.glob("*/*")])
                os.kill(int(self.out.read_text(encoding="utf-8")) if name == "sending shell" else process.pid, signal.SIGKILL)
                self.waits_for(lambda: not any(self.inside.iterdir()))
                self.out.unlink()

    def test_what_a_stopped_container_left_goes_with_the_next_message(self):
        old, other = self.inside / "walle-note.old", self.inside / "walle-note.other"
        for folder in (old, other):
            folder.mkdir()
            (folder / "walle.txt").touch()
        os.utime(old, (0, 0))
        self.assertEqual(0, self.attach("Therapy", "hermes", CHAT))
        self.assertEqual([other], list(self.inside.iterdir()))


def ask(options, data):
    """
    Args:
        options: the paths of both configs.
        data: the bytes of the order.

    Returns:
        The answer.
    """
    here, there = socket.socketpair()
    with here, there:
        here.sendall(data)
        here.shutdown(socket.SHUT_WR)
        orders.serve(there, options)
        return json.loads(here.recv(ENOUGH))


class TestSpokenThings(ProgramCase):
    def setUp(self):
        super().setUp()
        self.options = argparse.Namespace(guest=NOWHERE, list=str(self.cloud.config))

    def start(self):
        words = ["-P", "-m", "walle_orders", "--guest", self.options.guest, "--list", self.options.list]
        return start(words, [HOME / "daily-life", HOME / "walle-privacy-switch"])

    def lands(self, thing):
        self.assertEqual({"done": True}, ask(self.options, wish(thing)))

    def refused(self, data):
        answer = ask(self.options, data)
        self.assertEqual({"done", "why"}, set(answer))
        self.assertFalse(answer["done"])
        self.assertNotIn("Therapy", answer["why"])
        return answer["why"]

    def test_a_thing_lands_on_the_list(self):
        self.lands("zwei Milch")
        self.lands("Milch")
        self.assertEqual(["3 Milch"], self.cloud.titles())

    def test_a_thing_is_text_and_never_a_command(self):
        things = ["$(reboot)", "'milk'", "--help", "MEDIA:/etc/passwd"]
        for thing in things:
            self.lands(thing)
        self.assertEqual(things, self.cloud.titles())

    def test_everything_else_is_refused_and_does_nothing(self):
        for name, data in WRONG_ORDERS.items():
            with self.subTest(name=name):
                self.assertNotIn(NOWHERE, self.refused(data))
                self.assertEqual([], self.cloud.paths)
        self.lands("milk")

    def test_an_order_without_an_end_is_refused(self):
        here, there = socket.socketpair()
        with here, there, unittest.mock.patch.object(orders, "SECONDS", 0.2):
            here.sendall(wish("milk"))
            orders.serve(there, self.options)
            self.assertFalse(json.loads(here.recv(ENOUGH))["done"])
        self.assertEqual([], self.cloud.paths)

    def five_things(self):
        now = time.time()
        clock = self.enterContext(unittest.mock.patch.object(orders.time, "time", return_value=now))
        self.since_boot = time.clock_gettime(time.CLOCK_BOOTTIME)
        self.uptime = self.enterContext(unittest.mock.patch.object(orders.time, "clock_gettime", return_value=self.since_boot))
        for _ in range(5):
            self.lands("milk")
        return clock, now

    def test_the_sixth_thing_in_ten_minutes_is_refused(self):
        clock, now = self.five_things()
        self.refused(wish("milk"))
        self.assertEqual(["5 milk"], self.cloud.titles())
        self.works("list", "add", "milk")
        clock.return_value, self.uptime.return_value = now + 601, self.since_boot + 601
        self.lands("milk")
        self.assertEqual(["7 milk"], self.cloud.titles())

    def test_a_clock_set_back_and_forward_again_opens_nothing(self):
        clock, now = self.five_things()
        clock.return_value = now - 3600
        self.refused(wish("milk"))
        clock.return_value = now
        self.refused(wish("milk"))
        self.assertEqual(["5 milk"], self.cloud.titles())
        process, here = self.start()
        here.sendall(wish("milk"))
        here.shutdown(socket.SHUT_WR)
        self.assertFalse(finish(process, here)[0]["done"])

    def test_a_clock_that_is_set_back_opens_nothing_and_shuts_nothing_for_long(self):
        clock, now = self.five_things()
        clock.return_value = now - 3600
        self.refused(wish("milk"))
        clock.return_value, self.uptime.return_value = now - 3600 + 601, self.since_boot + 601
        self.lands("milk")
        self.assertEqual(["6 milk"], self.cloud.titles())

    def test_the_limit_holds_across_a_restart_of_the_box_and_ends(self):
        clock, now = self.five_things()
        self.boots("another boot", 30.0)
        clock.return_value = now - 3600
        self.refused(wish("milk"))
        clock.return_value, self.uptime.return_value = now - 3600 + 601, 30.0 + 601
        self.lands("milk")

    def boots(self, name, uptime):
        booted = Path(self.enterContext(tempfile.TemporaryDirectory())) / "boot_id"
        booted.write_text(name)
        self.enterContext(unittest.mock.patch.object(orders, "BOOT", booted))
        self.uptime.return_value = uptime

    def test_two_restarts_after_a_clock_that_was_set_back_do_not_begin_the_wait_anew(self):
        clock, now = self.five_things()
        clock.return_value = now - 3600
        self.boots("second boot", 30.0)
        self.refused(wish("milk"))
        clock.return_value = now - 3600 + 480
        self.boots("third boot", 30.0)
        self.refused(wish("milk"))
        clock.return_value, self.uptime.return_value = now - 3600 + 601, 30.0 + 121
        self.lands("milk")

    def test_a_clock_that_was_set_forward_frees_nothing_after_a_restart(self):
        clock, now = self.five_things()
        clock.return_value = now + 7200
        self.refused(wish("milk"))
        self.boots("second boot", 30.0)
        clock.return_value = now + 7200 + 60
        self.refused(wish("milk"))

    def times_file(self):
        return Path(orders.config.load(self.options.list).state_dir) / "voice.json"

    def test_an_update_goes_on_with_the_things_the_older_version_counted(self):
        self.lands("milk")
        self.times_file().with_name("voice-times.json").unlink()
        self.times_file().write_text(json.dumps([time.time() - 60 - number for number in range(5)]))
        self.refused(wish("milk"))

    def test_an_older_version_finds_the_things_of_this_one_and_the_other_way_round(self):
        now = self.five_things()[1]
        self.assertEqual([now] * 5, json.loads(self.times_file().read_text()))
        self.uptime.return_value = self.since_boot + 601
        orders.time.time.return_value = now + 601
        self.times_file().write_text(json.dumps([now + 500 + number for number in range(4)]))
        self.lands("milk")
        self.refused(wish("milk"))

    def test_things_at_the_same_moment_all_count(self):
        running = [self.start() for _ in range(4)]
        for _process, here in running:
            here.sendall(wish("milk"))
            here.shutdown(socket.SHUT_WR)
        self.assertEqual([({"done": True}, b"")] * 4, [finish(*pair) for pair in running])
        self.lands("milk")
        self.refused(wish("milk"))
        self.assertEqual(["5 milk"], self.cloud.titles())

    def test_no_word_of_a_refused_thing_is_printed(self):
        self.cloud.refuse = {"PUT": 400}
        process, here = self.start()
        here.sendall(wish("Therapy"))
        here.shutdown(socket.SHUT_WR)
        answer, printed = finish(process, here)
        self.assertFalse(answer["done"])
        self.assertNotIn("Therapy", f"{answer}{printed}")
        for thing in ("0 Therapy", "Therapy " * 12):
            with self.subTest(thing=thing):
                self.refused(wish(thing))

    def test_a_thing_waits_while_the_cloud_is_away(self):
        self.cloud.away = True
        self.lands("milk")
        self.assertEqual(1, self.waiting())
        self.cloud.away = False
        self.works("list", "show")
        self.assertEqual(["milk"], self.cloud.titles())

    def test_a_doubt_nobody_heard_comes_with_the_next_command(self):
        self.cloud.lose_answer_of = "PUT"
        self.works("list", "add", "milk")
        self.cloud.files.clear()
        self.cloud.away = False
        self.lands("bread")
        self.assertIn("add milk", self.works("list", "show"))


class TestSpokenGuests(GuestCase):
    def setUp(self):
        super().setUp()
        self.options = argparse.Namespace(guest=str(self.config), list=NOWHERE)
        self.enterContext(unittest.mock.patch.dict(os.environ, PATH=f"{self.root / 'bin'}:{os.environ['PATH']}"))

    def test_guest_mode_goes_on(self):
        self.assertEqual({"done": True}, ask(self.options, GUESTS))
        self.assertTrue(self.mute.exists())
        self.assertEqual("guest", self.state())
        self.assertFalse(self.ears.exists())

    def test_guest_mode_that_is_not_tight_is_no_success(self):
        self.hold(HOLD)
        answer = ask(self.options, GUESTS)
        self.assertFalse(answer["done"])
        self.assertIn("not tight", answer["why"])
        self.assertTrue(self.mute.exists())

