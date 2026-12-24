import errno
import os
import shutil
import signal
import socket
import subprocess
import tempfile
import threading
import unittest
from collections.abc import Callable, Iterator
from concurrent.futures import ThreadPoolExecutor
from contextlib import contextmanager
from pathlib import Path
from typing import Any

BOX = Path(__file__).resolve().parents[3] / "scripts" / "agent" / "cozmo" / "box"
TOOLS = ("ip", "nft", "bash")
SERVICE, STRANGER = 4242, 4343
ROBOT = ("172.31.1.1", 5551)
OWN = "172.31.1.172"
STUBS = Path(__file__).parent / "stubs"


class Room:
    def __init__(self) -> None:
        self._thread = ThreadPoolExecutor(1)
        self.number = self.run(self._enter)
        self.ip("link", "set", "lo", "up")

    def _enter(self) -> int:
        os.unshare(os.CLONE_NEWNET)
        return threading.get_native_id()

    def run(self, action: Callable[..., Any], *details: Any) -> Any:
        return self._thread.submit(action, *details).result()

    def ip(self, *words: str) -> str:
        done = self.run(lambda: subprocess.run(["ip", *words], check=True, capture_output=True, text=True))
        return done.stdout

    def leave(self) -> None:
        self._thread.shutdown()


@contextmanager
def user(number: int) -> Iterator[None]:
    os.seteuid(number)
    try:
        yield
    finally:
        os.seteuid(0)


@unittest.skipUnless(os.geteuid() == 0, "only root can build a network to try the fence in")
@unittest.skipUnless(all(map(shutil.which, TOOLS)), f"needs {', '.join(TOOLS)}")
class TestFence(unittest.TestCase):
    def setUp(self) -> None:
        self.folder = Path(self.enterContext(tempfile.TemporaryDirectory()))
        self.box, self.robot = Room(), Room()
        self.addCleanup(self.box.leave)
        self.addCleanup(self.robot.leave)
        self.box.ip("link", "add", "radio0", "type", "veth", "peer", "name", "cozmo0", "netns", str(self.robot.number))
        self.box.ip("link", "add", "home0", "type", "veth", "peer", "name", "home1")
        self.box.ip("address", "add", "192.0.2.10/24", "dev", "home0")
        for link in ("radio0", "home0", "home1"):
            self.box.ip("link", "set", link, "up")
        self.box.ip("route", "add", "default", "via", "192.0.2.1")
        self.robot.ip("address", "add", "172.31.1.1/24", "dev", "cozmo0")
        self.robot.ip("link", "set", "cozmo0", "up")
        self.before = self.box.ip("route")
        self.box.ip("address", "add", "172.31.1.10/24", "dev", "radio0")
        self.box.ip("route", "add", "default", "via", "172.31.1.1", "metric", "50")
        self.start()

    def start(self) -> None:
        fence = self.folder / "fence.nft"
        fence.write_text((BOX / "fence.nft").read_text().replace("skuid walle-cozmo", f"skuid {SERVICE}"))
        shutil.copy(BOX / "wifi.sh", self.folder)
        for tool in ("wpa_supplicant", "iw"):
            shutil.copy(STUBS / f"{tool}.sh", self.folder / tool)
            (self.folder / tool).chmod(0o755)
        (self.folder / "link").write_text("Connected to 02:00:00:00:00:01 (on radio0)\n")
        (self.folder / "wifi-key").write_text("ABCDEF123456")
        self.saw = self.folder / "saw"
        environment = {
            "PATH": f"{self.folder}:{os.environ['PATH']}",
            "WIFI_INTERFACE": "radio0",
            "WIFI_NETWORK": "Cozmo_AB12CD",
            "CREDENTIALS_DIRECTORY": str(self.folder),
            "RUNTIME_DIRECTORY": str(self.folder),
            "CLIENT_SAW": str(self.saw),
            "AIR": str(self.folder),
        }
        wifi = self.box.run(
            lambda: subprocess.Popen(["bash", self.folder / "wifi.sh"], env=environment, start_new_session=True)
        )
        self.addCleanup(wifi.wait)
        self.addCleanup(os.killpg, wifi.pid, signal.SIGKILL)
        self.assertTrue(self.soon(lambda: self.saw.exists() and "}" in self.saw.read_text()))

    def soon(self, reached: Callable[[], bool]) -> bool:
        pause = threading.Event()
        return any(reached() or pause.wait(0.05) for _ in range(200))

    def open(self, room: Room, kind: int, number: int, address: tuple[str, int]) -> socket.socket:
        def build() -> socket.socket:
            with user(number):
                return socket.socket(socket.AF_INET, kind)

        made = room.run(build)
        self.addCleanup(made.close)
        made.settimeout(0.5)
        made.bind(address)
        return made

    def blocked(self, sender: socket.socket, target: tuple[str, int]) -> bool:
        try:
            sender.sendto(b"knock", target)
        except OSError as error:
            return error.errno == errno.EPERM
        return False

    def test_the_service_talks_to_the_robot_and_to_nothing_else(self) -> None:
        robot = self.open(self.robot, socket.SOCK_DGRAM, 0, ROBOT)
        service = self.open(self.box, socket.SOCK_DGRAM, SERVICE, ("0.0.0.0", 0))
        service.sendto(b"hello", ROBOT)
        greeting, sender = robot.recvfrom(100)
        self.assertEqual((greeting, sender[0]), (b"hello", OWN))
        robot.sendto(b"here", sender)
        self.assertEqual(service.recvfrom(100), (b"here", ROBOT))
        for target in ((ROBOT[0], 80), (ROBOT[0], 53), ("172.31.1.2", 5551), ("192.0.2.1", 443), ("198.51.100.7", 53)):
            with self.subTest(target=target):
                self.assertTrue(self.blocked(service, target))
        own = self.open(self.box, socket.SOCK_DGRAM, 0, ("127.0.0.1", 0))
        service.sendto(b"speech", own.getsockname())
        self.assertEqual(own.recvfrom(100)[0], b"speech")

    def test_nobody_else_reaches_the_robot(self) -> None:
        for number in (0, STRANGER):
            with self.subTest(user=number):
                sender = self.open(self.box, socket.SOCK_DGRAM, number, ("0.0.0.0", 0))
                self.assertTrue(self.blocked(sender, ROBOT))
                self.assertFalse(self.blocked(sender, ("198.51.100.7", 53)))

    def test_the_robot_opens_nothing_in_the_box(self) -> None:
        inside = self.open(self.box, socket.SOCK_DGRAM, 0, (OWN, 9000))
        web = self.open(self.box, socket.SOCK_STREAM, 0, ("0.0.0.0", 8080))
        web.listen()
        self.open(self.robot, socket.SOCK_DGRAM, 0, ROBOT).sendto(b"knock", (OWN, 9000))
        with self.assertRaises(TimeoutError):
            inside.recvfrom(100)
        with self.assertRaises(TimeoutError):
            self.open(self.robot, socket.SOCK_STREAM, 0, ("172.31.1.1", 0)).connect((OWN, 8080))

    def test_the_fence_comes_back_when_somebody_clears_the_firewall(self) -> None:
        fence = self.rules()
        self.assertIn("radio0", fence)
        self.box.run(lambda: subprocess.run(["nft", "flush", "ruleset"], check=True))
        self.assertTrue(self.soon(lambda: self.rules() == fence))

    def rules(self) -> str:
        return self.box.run(lambda: subprocess.check_output(["nft", "list", "ruleset"], text=True))

    def test_nobody_else_can_pretend_to_be_the_robot(self) -> None:
        stranger = Room()
        self.addCleanup(stranger.leave)
        self.box.ip("link", "set", "home1", "netns", str(stranger.number))
        stranger.ip("address", "add", "192.0.2.99/24", "dev", "home1")
        stranger.ip("address", "add", "172.31.1.1/32", "dev", "lo")
        stranger.ip("link", "set", "home1", "up")
        service = self.open(self.box, socket.SOCK_DGRAM, SERVICE, ("0.0.0.0", 0))
        target = ("192.0.2.10", service.getsockname()[1])
        self.open(stranger, socket.SOCK_DGRAM, 0, ("192.0.2.99", 5551)).sendto(b"honest", target)
        self.assertEqual(service.recvfrom(100)[0], b"honest")
        self.open(stranger, socket.SOCK_DGRAM, 0, ROBOT).sendto(b"false", target)
        with self.assertRaises(TimeoutError):
            service.recvfrom(100)

    def test_a_missing_adapter_sends_nothing_to_the_internet(self) -> None:
        self.box.ip("link", "delete", "radio0")
        service = self.open(self.box, socket.SOCK_DGRAM, SERVICE, ("0.0.0.0", 0))
        self.assertTrue(self.blocked(service, ROBOT))

    def test_address_and_link_come_back(self) -> None:
        way = self.box.ip("route")
        self.box.ip("address", "flush", "dev", "radio0")
        self.assertTrue(self.soon(lambda: self.box.ip("route") == way))
        self.box.ip("link", "set", "radio0", "down")
        self.assertTrue(self.soon(lambda: self.box.ip("route") == way))

    def test_the_box_keeps_its_own_way(self) -> None:
        after = self.box.ip("route").splitlines()
        added = [line.split() for line in after if line not in self.before.splitlines()]
        self.assertEqual([line[:3] for line in added], [["172.31.1.1", "dev", "radio0"]])
        self.assertEqual(len(after), len(self.before.splitlines()) + 1)
        self.assertIn('ssid="Cozmo_AB12CD"', self.saw.read_text())
        self.assertIn('psk="ABCDEF123456"', self.saw.read_text())


if __name__ == "__main__":
    unittest.main()
