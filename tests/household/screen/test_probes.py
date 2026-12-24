from __future__ import annotations

import os
import subprocess
import tempfile
import time
import unittest
import unittest.mock
from pathlib import Path

from scripts.household.screen import projector, reach
from tests.household.screen import bench

KIOSK = bench.REPO / "scripts" / "household" / "screen" / "box" / "kiosk.sh"


def tool(folder: Path, name: str, body: str) -> None:
    path = folder / name
    path.write_text(f"#!/bin/sh\n{body}\n", encoding="utf-8")
    path.chmod(0o755)


def anywhere(host: str) -> bool:
    return True


def here(host: str) -> bool:
    return host == "127.0.0.1"


class Reach(unittest.TestCase):
    def setUp(self) -> None:
        self.web = bench.web(self, 200)
        self.other = bench.web(self, 200)

    def answers(self, url: str) -> bool:
        return reach.visit(url, 2, anywhere)[0]

    def test_page_that_loads_answers(self) -> None:
        self.assertEqual(reach.visit(self.web.url, 2, here), (True, ""))

    def test_sign_in_and_missing_page_still_answer(self) -> None:
        for status in (401, 403, 404):
            with self.subTest(status=status):
                self.web.server.status = status
                self.assertTrue(self.answers(self.web.url))

    def test_server_error_does_not_answer(self) -> None:
        for status in (500, 502, 503):
            with self.subTest(status=status):
                self.web.server.status = status
                self.assertFalse(self.answers(self.web.url))

    def test_way_is_followed_to_its_end_across_hosts_the_browser_may_find(self) -> None:
        self.web.forward(f"{self.other.url}sign-in")
        self.assertEqual(reach.visit(self.web.url, 2, here), (True, ""))
        self.assertEqual(self.other.server.hits, 1)

    def test_way_that_ends_at_a_dead_or_failing_server_does_not_answer(self) -> None:
        self.web.forward(f"http://127.0.0.1:{bench.free_port()}/")
        self.assertEqual(reach.visit(self.web.url, 2, here), (False, ""))
        self.other.server.status = 503
        self.web.forward(f"{self.other.url}sign-in")
        self.assertEqual(reach.visit(self.web.url, 2, here), (False, ""))

    def test_host_the_browser_may_not_find_is_named_and_never_asked(self) -> None:
        self.web.forward(f"http://localhost:{self.other.port}/sign-in")
        self.assertEqual(reach.visit(self.web.url, 2, here), (True, "localhost"))
        self.assertEqual(self.other.server.hits, 0)

    def test_way_without_an_end_or_without_a_host_does_not_answer(self) -> None:
        self.web.forward(self.web.url)
        self.assertEqual(reach.visit(self.web.url, 2, here), (False, ""))
        self.web.forward("mailto:nobody")
        self.assertEqual(reach.visit(self.web.url, 2, here), (False, ""))

    def test_way_that_leaves_the_web_is_never_opened(self) -> None:
        scratch = tempfile.TemporaryDirectory()
        self.addCleanup(scratch.cleanup)
        pipe = Path(scratch.name) / "pipe"
        os.mkfifo(pipe)
        self.web.forward(f"file://localhost{pipe}")
        for address in (self.web.url, f"file://localhost{pipe}", f"ftp://127.0.0.1:{self.other.port}/"):
            with self.subTest(address=address):
                self.assertEqual(reach.visit(address, 1, anywhere), (False, ""))
                with self.assertRaises(OSError):
                    os.close(os.open(pipe, os.O_WRONLY | os.O_NONBLOCK))

    def test_way_that_takes_too_long_does_not_answer(self) -> None:
        self.web.server.pause = 0.8
        self.other.server.pause = 0.8
        self.web.forward(f"http://localhost:{self.other.port}/sign-in")
        started = time.monotonic()
        self.assertEqual(reach.visit(self.web.url, 1, anywhere), (False, ""))
        self.assertLess(time.monotonic() - started, 3)

    def test_question_that_never_waits_tells_running_from_answered(self) -> None:
        self.web.server.pause = 0.3
        heard = reach.ask(self.web.url, 2, here)
        self.assertIsNone(heard())
        end = time.monotonic() + 5
        while heard() is None and time.monotonic() < end:
            time.sleep(0.01)
        self.assertEqual(heard(), (True, ""))
        gone = reach.ask(f"http://127.0.0.1:{bench.free_port()}/", 1, here)
        while gone() is None and time.monotonic() < end:
            time.sleep(0.01)
        self.assertEqual(gone(), (False, ""))

    def test_closed_port_does_not_answer(self) -> None:
        self.assertFalse(self.answers(f"http://127.0.0.1:{bench.free_port()}/"))

    def test_broken_address_does_not_answer(self) -> None:
        for url in ("not an address", "http://[broken/", "http://", ""):
            with self.subTest(url=url):
                self.assertFalse(self.answers(url))


class Connector(unittest.TestCase):
    def setUp(self) -> None:
        scratch = tempfile.TemporaryDirectory()
        self.addCleanup(scratch.cleanup)
        self.folder = Path(scratch.name)
        self.pattern = str(self.folder / "drm" / "card*-HDMI-A-*")

    def test_plugged_projector_is_found(self) -> None:
        bench.plug(self.folder, "connected")
        self.assertEqual(projector.connected(self.pattern), str(self.folder / "drm" / bench.CONNECTOR))

    def test_unplugged_or_missing_connector_means_none(self) -> None:
        self.assertEqual(projector.connected(self.pattern), "")
        bench.plug(self.folder, "disconnected")
        self.assertEqual(projector.connected(self.pattern), "")
        (self.folder / "drm" / bench.CONNECTOR / "status").unlink()
        self.assertEqual(projector.connected(self.pattern), "")

    def test_second_port_counts_too(self) -> None:
        bench.plug(self.folder, "disconnected")
        second = self.folder / "drm" / "card1-HDMI-A-2"
        second.mkdir()
        (second / "status").write_text("connected\n", encoding="ascii")
        self.assertEqual(projector.connected(self.pattern), str(second))


class Cec(unittest.TestCase):
    def setUp(self) -> None:
        scratch = tempfile.TemporaryDirectory()
        self.addCleanup(scratch.cleanup)
        self.folder = Path(scratch.name)
        self.log = self.folder / "calls"
        self.enterContext(unittest.mock.patch.dict(os.environ, {"PATH": f"{self.folder}:/usr/bin:/bin"}))

    def test_standby_and_wake_go_to_the_television_address(self) -> None:
        tool(self.folder, "cec-ctl", f'echo "$@" >> {self.log}')
        self.assertTrue(projector.cec("/dev/cec7", "standby"))
        self.assertTrue(projector.cec("/dev/cec7", "wake"))
        calls = [line.split() for line in self.log.read_text(encoding="utf-8").splitlines()]
        self.assertEqual(len(calls), 2)
        self.assertNotEqual(calls[0], calls[1])
        for call in calls:
            self.assertEqual(call[call.index("-d") + 1], "/dev/cec7")
            self.assertEqual(call[call.index("--to") + 1], "0")

    def test_no_device_sends_nothing(self) -> None:
        tool(self.folder, "cec-ctl", f'echo "$@" >> {self.log}')
        self.assertFalse(projector.cec(projector.NO_DEVICE, "standby"))
        self.assertFalse(self.log.exists())

    def test_projector_that_does_not_understand_is_told_apart(self) -> None:
        tool(self.folder, "cec-ctl", "echo 'Tx, Not Acknowledged (1), Max Retries'")
        self.assertFalse(projector.cec("/dev/cec7", "standby"))
        tool(self.folder, "cec-ctl", "exit 1")
        self.assertFalse(projector.cec("/dev/cec7", "standby"))

    def test_missing_tool_is_no_answer(self) -> None:
        with unittest.mock.patch.dict(os.environ, {"PATH": str(self.folder)}):
            self.assertFalse(projector.cec("/dev/cec7", "standby"))


class KioskScript(unittest.TestCase):
    def setUp(self) -> None:
        scratch = tempfile.TemporaryDirectory()
        self.addCleanup(scratch.cleanup)
        self.folder = Path(scratch.name)
        self.seen = self.folder / "seen"
        tool(self.folder, "cage", f'{{ echo "$@"; env | grep -E "^(WLR|LIBSEAT)_" | sort; }} > {self.seen}')
        self.environment = {
            "PATH": f"{self.folder}:/usr/bin:/bin",
            "SCREEN_CONNECTOR": str(self.folder / "drm" / "card*-HDMI-A-*"),
            "SCREEN_BACKENDS": "drm",
            "SCREEN_SEAT": "noop",
        }

    def run_script(self) -> subprocess.CompletedProcess:
        return subprocess.run(["bash", str(KIOSK)], env=self.environment, capture_output=True, text=True, timeout=20, check=False)

    def seen_values(self) -> dict[str, str]:
        lines = self.seen.read_text(encoding="utf-8").splitlines()[1:]
        return dict(line.split("=", 1) for line in lines)

    def test_compositor_gets_the_card_of_the_plugged_projector(self) -> None:
        bench.plug(self.folder, "connected")
        self.assertEqual(self.run_script().returncode, 0)
        values = self.seen_values()
        self.assertEqual(values["WLR_DRM_DEVICES"], "/dev/dri/card1")
        self.assertEqual((values["WLR_BACKENDS"], values["LIBSEAT_BACKEND"], values["WLR_LIBINPUT_NO_DEVICES"]), ("drm", "noop", "1"))

    def test_compositor_starts_the_session_as_its_only_program(self) -> None:
        bench.plug(self.folder, "connected")
        self.run_script()
        words = self.seen.read_text(encoding="utf-8").splitlines()[0].split()
        self.assertEqual(words[0], "--")
        self.assertEqual(words[-1], "scripts.household.screen.kiosk.session")

    def test_no_projector_ends_with_an_error_and_no_compositor(self) -> None:
        bench.plug(self.folder, "disconnected")
        done = self.run_script()
        self.assertNotEqual(done.returncode, 0)
        self.assertTrue(done.stderr)
        self.assertFalse(self.seen.exists())

    def test_headless_backend_needs_no_projector(self) -> None:
        self.environment["SCREEN_BACKENDS"] = "headless"
        self.assertEqual(self.run_script().returncode, 0)
        self.assertNotIn("WLR_DRM_DEVICES", self.seen_values())

    def test_every_missing_setting_ends_with_an_error_that_names_it(self) -> None:
        bench.plug(self.folder, "connected")
        for key in ("SCREEN_CONNECTOR", "SCREEN_BACKENDS", "SCREEN_SEAT"):
            with self.subTest(key=key):
                kept = self.environment.pop(key)
                done = self.run_script()
                self.environment[key] = kept
                self.assertNotEqual(done.returncode, 0)
                self.assertIn(key, done.stderr)
                self.assertFalse(self.seen.exists())


if __name__ == "__main__":
    unittest.main()
