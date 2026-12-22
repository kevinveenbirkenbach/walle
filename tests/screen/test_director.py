from __future__ import annotations

import contextlib
import io
import tempfile
import unittest
from dataclasses import replace
from pathlib import Path

from scripts.screen import control, director, projector
from tests.screen import bench

KIOSK = "kiosk.service"
MENU = "menu.service"


class Machine:
    def __init__(self) -> None:
        self.alive: set[str] = set()
        self.refused: set[str] = set()
        self.calls: list[tuple[str, str]] = []

    def start(self, unit: str) -> bool:
        self.calls.append(("start", unit))
        if unit in self.refused:
            return False
        self.alive.add(unit)
        return True

    def stop(self, unit: str) -> bool:
        self.calls.append(("stop", unit))
        self.alive.discard(unit)
        return True

    def cec(self, device: str, action: str) -> bool:
        self.calls.append(("cec", action))
        return True

    def count(self, call: tuple[str, str]) -> int:
        return self.calls.count(call)


class Stage(unittest.TestCase):
    def setUp(self) -> None:
        scratch = tempfile.TemporaryDirectory()
        self.addCleanup(scratch.cleanup)
        self.enterContext(contextlib.redirect_stdout(io.StringIO()))
        self.folder = Path(scratch.name)
        self.box = bench.box(self.folder, {})
        self.machine = Machine()
        self.now = 5000.0
        system = director.System(
            connected=projector.connected,
            start=self.machine.start,
            stop=self.machine.stop,
            alive=lambda unit: unit in self.machine.alive,
            cec=self.machine.cec,
        )
        self.director = director.Director(self.box, system, lambda: self.now)

    def steps(self, count: int) -> None:
        for _ in range(count):
            self.director.step()
            self.now += director.TICK

    def put(self, **changes: object) -> None:
        control.update(self.box.run_dir, lambda current: replace(current, **changes))

    def on(self) -> control.Control:
        return control.read(self.box.run_dir)


class Projector(Stage):
    def test_kiosk_starts_once_when_a_projector_is_plugged_in(self) -> None:
        self.steps(20)
        self.assertEqual(self.machine.calls, [("start", KIOSK)])

    def test_nothing_starts_without_a_projector(self) -> None:
        bench.plug(self.folder, "disconnected")
        self.steps(20)
        self.assertEqual(self.machine.calls, [])

    def test_plug_starts_and_unplug_stops_the_kiosk(self) -> None:
        bench.plug(self.folder, "disconnected")
        self.steps(3)
        bench.plug(self.folder, "connected")
        self.steps(3)
        self.assertEqual(self.machine.alive, {KIOSK})
        bench.plug(self.folder, "disconnected")
        self.steps(3)
        self.assertEqual(self.machine.alive, set())
        self.assertEqual(self.machine.calls, [("start", KIOSK), ("stop", KIOSK)])

    def test_kiosk_that_died_is_started_again(self) -> None:
        self.steps(3)
        self.machine.alive.clear()
        self.steps(3)
        self.assertEqual(self.machine.count(("start", KIOSK)), 2)

    def test_off_sends_standby_once_and_leaving_off_wakes_once(self) -> None:
        self.put(show="off")
        self.steps(10)
        self.assertEqual(self.machine.count(("cec", "standby")), 1)
        self.assertEqual(self.machine.count(("cec", "wake")), 0)
        self.put(show="face")
        self.steps(10)
        self.assertEqual(self.machine.count(("cec", "standby")), 1)
        self.assertEqual(self.machine.count(("cec", "wake")), 1)

    def test_face_alone_sends_no_cec_message(self) -> None:
        self.steps(10)
        self.assertEqual([call for call in self.machine.calls if call[0] == "cec"], [])

    def test_replugged_projector_gets_standby_again_while_off(self) -> None:
        self.put(show="off")
        self.steps(3)
        bench.plug(self.folder, "disconnected")
        self.steps(3)
        bench.plug(self.folder, "connected")
        self.steps(3)
        self.assertEqual(self.machine.count(("cec", "standby")), 2)

    def test_broken_control_file_starts_again_with_the_face(self) -> None:
        for broken in ("", "{", "[]", '{"show": "cinema", "run": "", "card": "", "alarm": "", "card_until": 0, "news": 0}'):
            with self.subTest(text=broken):
                (self.box.run_dir / control.FILE_NAME).write_text(broken, encoding="utf-8")
                self.steps(1)
                self.assertEqual(self.on(), control.first(self.on().news))

    def test_missing_control_file_is_written_again(self) -> None:
        (self.box.run_dir / control.FILE_NAME).unlink()
        self.steps(1)
        self.assertEqual(self.on().show, "face")


class NativeProgram(Stage):
    def test_program_gets_the_screen_alone(self) -> None:
        self.steps(2)
        self.put(run=MENU)
        self.steps(2)
        self.assertEqual(self.machine.alive, {MENU})
        self.assertLess(self.machine.calls.index(("stop", KIOSK)), self.machine.calls.index(("start", MENU)))

    def test_face_comes_back_when_the_program_ends(self) -> None:
        self.put(run=MENU)
        self.steps(director.GRACE_SECONDS + 2)
        self.assertEqual(self.on().run, MENU)
        self.machine.alive.discard(MENU)
        self.steps(2)
        self.assertEqual((self.on().show, self.on().run), ("face", ""))
        self.assertEqual(self.machine.alive, {KIOSK})

    def test_face_comes_back_when_the_program_crashes_at_once(self) -> None:
        self.put(run=MENU)
        self.steps(1)
        self.machine.alive.discard(MENU)
        self.steps(director.GRACE_SECONDS + 2)
        self.assertEqual((self.on().show, self.on().run), ("face", ""))
        self.assertEqual(self.machine.alive, {KIOSK})

    def test_face_comes_back_with_a_card_when_the_program_does_not_start(self) -> None:
        self.machine.refused.add(MENU)
        self.put(run=MENU)
        self.steps(3)
        self.assertEqual((self.on().show, self.on().run), ("face", ""))
        self.assertTrue(self.on().card)
        self.assertEqual(self.machine.alive, {KIOSK})
        self.assertEqual(self.machine.count(("start", MENU)), 1)

    def test_unit_outside_the_list_never_starts(self) -> None:
        self.put(run="ssh.service")
        self.steps(3)
        self.assertEqual(self.machine.count(("start", "ssh.service")), 0)
        self.assertEqual((self.on().show, self.on().run), ("face", ""))
        self.assertEqual(self.machine.alive, {KIOSK})

    def test_switching_the_picture_takes_the_screen_back(self) -> None:
        self.put(run=MENU)
        self.steps(3)
        self.put(run="", show="photos")
        self.steps(2)
        self.assertEqual(self.machine.alive, {KIOSK})
        self.assertEqual(self.machine.count(("stop", MENU)), 1)

    def test_unplugging_ends_the_program_and_clears_it(self) -> None:
        self.put(run=MENU)
        self.steps(3)
        bench.plug(self.folder, "disconnected")
        self.steps(2)
        self.assertEqual(self.machine.alive, set())
        self.assertEqual(self.on().run, "")

    def test_program_wakes_a_projector_that_was_off(self) -> None:
        self.put(show="off")
        self.steps(2)
        self.put(show="face", run=MENU)
        self.steps(2)
        self.assertEqual(self.machine.count(("cec", "wake")), 1)


if __name__ == "__main__":
    unittest.main()
