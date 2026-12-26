import os
import re
import shutil
import signal
import subprocess
import tempfile
import threading
import unittest
from collections.abc import Callable
from pathlib import Path

SCRIPT = Path(__file__).resolve().parents[3] / "scripts" / "agent" / "cozmo" / "box" / "wifi.sh"
STUBS = Path(__file__).parent / "stubs"
NEIGHBOUR, COZMO = "\tSSID: home\n", "\tSSID: Cozmo_AB12CD\n"
KERNEL_FORGETS = 30
JOINED, ALONE = "Connected to 02:00:00:00:00:01 (on radio)\n", "Not connected.\n"


class TestStick(unittest.TestCase):
    def setUp(self) -> None:
        self.folder = Path(self.enterContext(tempfile.TemporaryDirectory()))
        self.adapter = f"radio{os.getpid()}"
        (self.folder / "wifi.sh").write_text(SCRIPT.read_text().replace("LOOK_AGAIN=1\n", "LOOK_AGAIN=0.01\n"))
        for tool in ("ip", "iw", "wpa_supplicant"):
            shutil.copy(STUBS / f"{tool}.sh", self.folder / tool)
            (self.folder / tool).chmod(0o755)
        (self.folder / "nft").symlink_to(shutil.which("true"))
        (self.folder / "wifi-key").write_text("ABCDEF123456")
        (self.folder / "adapter").touch()
        (self.folder / "address").write_text("5: radio inet 172.31.1.10/24 scope global\n")
        self.air(ALONE, NEIGHBOUR)

    def air(self, link: str, scan: str) -> None:
        for name, text in (("link", link), ("scan", scan)):
            part = self.folder / f"{name}.part"
            part.write_text(text)
            part.replace(self.folder / name)

    def start(self) -> subprocess.Popen:
        environment = {
            "PATH": f"{self.folder}:{os.environ['PATH']}",
            "WIFI_INTERFACE": self.adapter,
            "WIFI_NETWORK": "Cozmo_AB12CD",
            "CREDENTIALS_DIRECTORY": str(self.folder),
            "RUNTIME_DIRECTORY": str(self.folder),
            "CLIENT_SAW": str(self.folder / "saw"),
            "AIR": str(self.folder),
        }
        wifi = subprocess.Popen(
            ["bash", self.folder / "wifi.sh"],
            env=environment,
            start_new_session=True,
            stdout=subprocess.DEVNULL,
            stderr=subprocess.PIPE,
            text=True,
        )
        self.addCleanup(wifi.communicate)
        self.addCleanup(self.end, wifi)
        return wifi

    def end(self, program: subprocess.Popen) -> None:
        if program.poll() is None:
            os.killpg(program.pid, signal.SIGKILL)

    def soon(self, reached: Callable[[], bool]) -> bool:
        pause = threading.Event()
        return any(reached() or pause.wait(0.05) for _ in range(400))

    def says(self, word: str) -> bool:
        state = self.folder / "state"
        return self.soon(lambda: state.exists() and state.read_text() == f"{word}\n")

    def calls(self) -> list[str]:
        written = self.folder / "calls"
        return written.read_text().splitlines() if written.exists() else []

    def test_it_says_what_the_stick_hears(self) -> None:
        self.start()
        self.assertTrue(self.says("asleep"))
        for link, scan, word in (
            (ALONE, NEIGHBOUR + COZMO, "refused"),
            (JOINED, COZMO, "joined"),
            (JOINED, "", "joined"),
            (ALONE, "", "deaf"),
            (ALONE, "\tSSID: Cozmo_AB12CD2\n", "asleep"),
        ):
            with self.subTest(word=word):
                self.air(link, scan)
                self.assertTrue(self.says(word))

    def test_a_deaf_stick_is_switched_off_and_on_until_it_hears(self) -> None:
        self.air(ALONE, "")
        self.start()
        down, up = (f"ip link set {self.adapter} {way}" for way in ("down", "up"))
        awake = f"iw dev {self.adapter} set power_save off"
        self.assertTrue(self.soon(lambda: self.calls().count(down) >= 2))
        calls = [call for call in self.calls() if call in (down, awake)]
        self.assertEqual(calls[:4], [awake, down, awake, down])
        self.assertEqual(self.calls()[self.calls().index(down) + 1], up)
        self.air(ALONE, NEIGHBOUR)
        self.assertTrue(self.says("asleep"))
        before = self.calls()
        self.assertTrue(self.soon(lambda: self.calls().count(up) > before.count(up) + 10))
        self.assertEqual(before.count(down), self.calls().count(down))

    def test_a_stick_that_stays_deaf_is_left_alone_after_five_tries(self) -> None:
        script = self.folder / "wifi.sh"
        script.write_text(script.read_text().replace("DEAF_LOOKS=20\n", "DEAF_LOOKS=2\n"))
        self.air(ALONE, "")
        self.start()
        down, up = (f"ip link set {self.adapter} {way}" for way in ("down", "up"))
        self.assertTrue(self.soon(lambda: self.calls().count(down) == 5))
        before = self.calls().count(up)
        self.assertTrue(self.soon(lambda: self.calls().count(up) > before + 10))
        self.assertEqual(self.calls().count(down), 5)
        self.air(ALONE, NEIGHBOUR)
        self.assertTrue(self.says("asleep"))
        self.air(ALONE, "")
        self.assertTrue(self.soon(lambda: self.calls().count(down) > 5))

    def test_one_search_that_hears_nothing_is_not_taken_for_deafness(self) -> None:
        found = re.findall(r"^(\w+)=(\d+)$", SCRIPT.read_text(), re.MULTILINE)
        numbers = {name: int(value) for name, value in found}
        silent = (2 * numbers["SCAN_SECONDS"] - KERNEL_FORGETS) // (numbers["LOOK_AGAIN"] * numbers["STICK_ROUNDS"]) + 1
        looks = self.folder / "looks"
        looks.write_text(3 * (NEIGHBOUR + silent * "\n"))
        self.start()
        self.assertTrue(self.soon(lambda: not looks.read_text()))
        self.assertTrue(self.says("asleep"))
        self.assertNotIn(f"ip link set {self.adapter} down", self.calls())

    def test_it_waits_for_a_missing_stick(self) -> None:
        (self.folder / "adapter").unlink()
        self.start()
        self.assertTrue(self.says("absent"))
        (self.folder / "adapter").touch()
        self.assertTrue(self.says("asleep"))

    def test_an_old_address_goes_and_its_own_comes_back(self) -> None:
        address = self.folder / "address"
        self.start()
        self.assertTrue(self.says("asleep"))
        self.assertNotIn("172.31.1.10/24", address.read_text())
        address.write_text("")
        self.assertTrue(self.soon(lambda: "172.31.1.172 peer 172.31.1.1/32" in address.read_text()))

    def test_a_second_client_on_the_stick_is_named(self) -> None:
        other = self.folder / "dhclient"
        shutil.copy(Path(__file__).parent / "dhclient_stub.sh", other)
        other.chmod(0o755)
        client = subprocess.Popen([other, self.adapter], stdin=subprocess.PIPE)
        self.addCleanup(client.communicate)
        name = Path(f"/proc/{client.pid}/comm")
        self.assertTrue(self.soon(lambda: name.read_text() == "dhclient\n"))
        wifi = self.start()
        _, said = wifi.communicate(timeout=20)
        self.assertEqual(wifi.returncode, 1)
        self.assertIn(f"process {client.pid} already steers", said)
        self.assertFalse((self.folder / "saw").exists())


if __name__ == "__main__":
    unittest.main()
