import os
import stat
import subprocess
import sys
from pathlib import Path
from unittest import main, mock

from scripts.voice import __main__ as program
from scripts.voice import state
from scripts.voice.sound.guard import Guard, Kernel
from tests.voice.room import Room

HOLD = "import os, sys, time; open('/proc/self/comm', 'wb').write('wohnzimmer-gehör'.encode()); os.open(sys.argv[1], os.O_RDWR | os.O_NOCTTY); print(flush=True); time.sleep(60)"


class Recorders(Room):
    def setUp(self):
        super().setUp()
        for folder in ("dev/snd", "sys/bus/usb/devices/1-1:1.0", "sys/bus/usb/devices/1-1", "proc/asound"):
            (self.path / folder).mkdir(parents=True)
        self.nodes = {name: self.terminal(name) for name in ("snd/pcmC2D0c", "video0", "bus/usb/001/007", "snd/pcmC2D0p", "bus/usb/001/008")}
        self.usb("1-1", "0e", "7")
        self.usb("1-2", "03", "8")
        board = state.Board(self.path / "run", state.now)
        self.mute = state.Mute(board, self.path / "keep")
        self.now = 0.0
        self.guard = Guard(self.mute, Kernel(self.path / "dev", Path("/proc"), self.path / "sys"), lambda: self.now, self.logs.append)
        self.guard.step()

    def terminal(self, name):
        other, node = os.openpty()
        path = Path(os.ttyname(node))
        os.close(node)
        self.addCleanup(os.close, other)
        path.chmod(0o620)
        (self.path / "dev" / name).parent.mkdir(parents=True, exist_ok=True)
        (self.path / "dev" / name).symlink_to(path)
        return path

    def usb(self, device, kind, number):
        for folder in (device, f"{device}:1.0"):
            (self.path / "sys/bus/usb/devices" / folder).mkdir(exist_ok=True)
        (self.path / f"sys/bus/usb/devices/{device}:1.0/bInterfaceClass").write_text(f"{kind}\n")
        (self.path / f"sys/bus/usb/devices/{device}/busnum").write_text("1\n")
        (self.path / f"sys/bus/usb/devices/{device}/devnum").write_text(f"{number}\n")

    def open_nodes(self):
        return {name for name, node in self.nodes.items() if stat.S_IMODE(node.stat().st_mode)}

    def record(self, name):
        program = subprocess.Popen([sys.executable, "-c", HOLD, str(self.nodes[name])], stdout=subprocess.PIPE)
        self.addCleanup(program.stdout.close)
        self.addCleanup(program.wait)
        self.addCleanup(program.kill)
        program.stdout.readline()
        return program

    def pass_seconds(self, seconds):
        for _ in range(int(seconds * 10)):
            self.now += 0.1
            self.guard.step()

    def test_nobody_opens_a_microphone_or_camera_during_a_mute(self):
        for name, begin in (("person", self.mute.close), ("service", lambda: (self.path / "run/mute").write_text("walle-guest")), ("guest", self.guest)):
            with self.subTest(name):
                self.assertEqual(self.open_nodes(), set(self.nodes))
                begin()
                self.guard.step()
                self.assertEqual(self.open_nodes(), {"snd/pcmC2D0p", "bus/usb/001/008"})
                for left in (self.path / "run").iterdir():
                    left.unlink()
                (self.path / "keep/mute").unlink(missing_ok=True)
                self.guard.step()
                self.assertEqual({stat.S_IMODE(node.stat().st_mode) for node in self.nodes.values()}, {0o620})

    def test_ends_every_program_that_still_records(self):
        programs = [self.record(name) for name in ("snd/pcmC2D0c", "video0", "bus/usb/001/007")]
        player = self.record("snd/pcmC2D0p")
        self.pass_seconds(2)
        self.assertEqual([program.poll() for program in programs], [None] * 3)
        self.mute.close()
        self.pass_seconds(0.8)
        self.assertEqual([program.poll() for program in programs], [None] * 3)
        self.pass_seconds(0.4)
        self.assertEqual([program.wait(5) for program in programs], [-9] * 3)
        self.assertIsNone(player.poll())
        self.assertEqual(len(self.logs), 3)

    def test_ends_a_program_that_comes_during_a_mute(self):
        self.mute.close()
        self.pass_seconds(3)
        self.nodes["video0"].chmod(0o600)
        late = self.record("video0")
        self.pass_seconds(1.1)
        self.assertEqual((late.wait(5), "video0" in self.open_nodes()), (-9, False))

    def test_ends_the_program_the_kernel_names(self):
        program = subprocess.Popen(["sleep", "60"])
        self.addCleanup(program.wait)
        self.addCleanup(program.kill)
        status = self.path / "proc/asound/card2/pcm0c/sub0/status"
        status.parent.mkdir(parents=True)
        status.write_text(f"state: RUNNING\nowner_pid   : {program.pid}\n")
        self.guard.kernel = Kernel(self.path / "dev", self.path / "proc", self.path / "sys")
        (self.path / f"proc/{program.pid}").mkdir()
        (self.path / f"proc/{program.pid}/comm").write_text("sleep\n")
        self.mute.close()
        self.pass_seconds(1.2)
        self.assertEqual(program.wait(5), -9)

    def test_opens_what_an_earlier_guard_left_closed(self):
        self.nodes["snd/pcmC2D0c"].chmod(0)
        self.guard = Guard(self.mute, self.guard.kernel, lambda: self.now, self.logs.append)
        self.guard.step()
        self.assertEqual(self.open_nodes(), set(self.nodes))

    def test_a_decoder_stays_open(self):
        def answers(_handle, _question, answer):
            answer[84:92] = capabilities.to_bytes(4, "little") * 2

        for capabilities, stays in ((0x04200001, False), (0x04204000, True), (0x04201000, False), (0x04000002, True)):
            with self.subTest(hex(capabilities)):
                self.mute.open()
                self.nodes["video0"].chmod(0o620)
                with mock.patch("fcntl.ioctl", answers):
                    self.guard = Guard(self.mute, self.guard.kernel, lambda: self.now, self.logs.append)
                    self.guard.step()
                    self.mute.close()
                    self.guard.step()
                self.assertEqual("video0" in self.open_nodes(), stays)

    def test_a_camera_that_comes_under_the_number_of_a_decoder_is_closed(self):
        with mock.patch("scripts.voice.sound.guard._number", return_value=5):
            for takes, name in ((False, "video0"), (True, "snd/pcmC2D0p")):
                with mock.patch("scripts.voice.sound.guard._takes_pictures", return_value=takes):
                    (self.path / "dev/video0").unlink()
                    (self.path / "dev/video0").symlink_to(self.nodes[name])
                    self.mute.close()
                    self.guard.step()
        self.assertEqual({"video0", "snd/pcmC2D0p"} & self.open_nodes(), {"video0"})

    def test_the_command_watches_the_mute_file(self):
        places = [str(self.path / name) for name in ("run", "keep", "voice.toml")]
        self.mute.close()
        with mock.patch.object(program, "Kernel", return_value=self.guard.kernel), mock.patch.object(program, "_stopped") as stopped:
            stopped.return_value.wait.side_effect = [False, True]
            self.assertEqual(program.main([*places, "guard"]), 0)
        self.assertNotIn("snd/pcmC2D0c", self.open_nodes())


if __name__ == "__main__":
    main()
