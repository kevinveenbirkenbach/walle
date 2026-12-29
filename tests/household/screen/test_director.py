from __future__ import annotations

import contextlib
import io
import tempfile
import unittest
from dataclasses import replace
from pathlib import Path

from scripts.household.screen import control, director, projector
from tests.household.screen import _bench as bench

KIOSK = "kiosk.service"
MENU = "menu.service"


class Machine:
    def __init__(self) -> None:
        self.alive: set[str] = set()
        self.refused: set[str] = set()
        self.stuck: set[str] = set()
        self.queued: set[str] = set()
        self.deaf = 0
        self.calls: list[tuple[str, str]] = []

    def start(self, unit: str) -> bool:
        self.calls.append(("start", unit))
        if unit in self.refused:
            return False
        if unit not in self.queued:
            self.alive.add(unit)
        return True

    def stop(self, unit: str) -> bool:
        self.calls.append(("stop", unit))
        if unit in self.stuck:
            return False
        self.alive.discard(unit)
        self.queued.discard(unit)
        return True

    def cec(self, device: str, action: str) -> bool:
        self.calls.append(("cec", action))
        self.deaf -= 1
        return self.deaf < 0

    def count(self, call: tuple[str, str]) -> int:
        return self.calls.count(call)

    def sent(self) -> list[str]:
        return [action for kind, action in self.calls if kind == "cec"]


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

    def test_kiosk_that_never_comes_up_is_asked_once_a_minute(self) -> None:
        self.machine.queued.add(KIOSK)
        self.steps(60)
        self.assertEqual(self.machine.count(("start", KIOSK)), 1)
        self.machine.queued.clear()
        self.steps(2)
        self.assertIn(KIOSK, self.machine.alive)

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
        self.assertEqual(self.machine.sent(), [])

    def ask(self, **changes: object) -> None:
        self.put(asked=self.now, **changes)

    def test_command_or_alarm_wakes_a_projector_somebody_else_sent_to_sleep(self) -> None:
        self.steps(2)
        warned = {"card": "Smoke", "alarm": "smoke", "card_until": self.now + 60}
        for number, changes in enumerate(({"show": "face"}, {"show": "films"}, {"run": MENU}, {"run": "", **warned}), 1):
            with self.subTest(changes=changes):
                self.ask(**changes)
                self.steps(3)
                self.assertEqual(self.machine.sent(), ["wake"] * number)

    def test_plain_card_and_a_new_start_wake_nobody(self) -> None:
        self.ask(card="Dinner is ready", card_until=self.now + 12)
        self.steps(20)
        self.ask(card="")
        self.director.sweep()
        self.steps(3)
        self.assertEqual(self.machine.sent(), [])

    def test_message_nobody_heard_is_sent_again_after_a_pause_but_not_for_ever(self) -> None:
        for off, action in ((True, "standby"), (False, "wake")):
            for deaf, count in ((2, 3), (director.TRIES + 5, director.TRIES)):
                with self.subTest(action=action, deaf=deaf):
                    self.machine.calls.clear()
                    self.machine.deaf = deaf
                    self.ask(show="off" if off else "face")
                    self.steps(director.PAUSE)
                    self.assertEqual(self.machine.sent(), [action])
                    self.steps(director.PAUSE * director.TRIES * 2)
                    self.assertEqual(self.machine.sent(), [action] * count)

    def test_wake_that_was_lost_without_a_plug_signal_is_sent_again(self) -> None:
        self.ask(show="off")
        self.steps(2)
        bench.plug(self.folder, "disconnected")
        self.machine.deaf = 1
        self.ask(show="face")
        self.steps(director.PAUSE + 5)
        self.assertEqual(self.machine.sent(), ["standby", "wake", "wake"])

    def test_alarm_during_off_wakes_and_goes_back_to_off(self) -> None:
        self.ask(show="off")
        self.steps(3)
        self.ask(card="Water", alarm="water", card_until=self.now + 60)
        self.steps(30)
        self.assertEqual(self.machine.sent(), ["standby", "wake"])
        self.steps(60)
        self.assertEqual((self.machine.sent(), self.on().show), (["standby", "wake", "standby"], "off"))

    def test_projector_switched_on_by_hand_during_off_is_left_alone(self) -> None:
        self.put(show="off")
        self.steps(3)
        bench.plug(self.folder, "disconnected")
        self.steps(3)
        bench.plug(self.folder, "connected")
        self.steps(3)
        self.assertEqual(self.machine.sent(), ["standby"])

    def test_projector_that_drops_its_plug_signal_while_off_is_still_woken(self) -> None:
        self.put(show="off")
        self.steps(2)
        bench.plug(self.folder, "disconnected")
        self.steps(3)
        self.assertEqual(self.machine.count(("cec", "wake")), 0)
        self.put(show="face")
        self.steps(5)
        self.assertEqual(self.machine.count(("cec", "wake")), 1)
        bench.plug(self.folder, "connected")
        self.steps(3)
        self.assertEqual((self.machine.count(("cec", "wake")), self.machine.count(("cec", "standby"))), (1, 1))

    def test_folder_that_another_program_keeps_locked_never_ends_the_director(self) -> None:
        self.put(run="other.service")
        with bench.held(self.box.run_dir):
            self.steps(2)
            self.assertEqual(self.on().run, "other.service")
        self.steps(2)
        self.assertEqual((self.on().run, self.on().show), ("", "face"))

    def test_wake_is_still_owed_after_the_director_started_again_while_off(self) -> None:
        self.put(show="off")
        self.steps(2)
        bench.plug(self.folder, "disconnected")
        self.steps(2)
        self.director.close()
        again = director.Director(self.box, self.director.system, lambda: self.now)
        again.sweep()
        again.step()
        self.put(show="face")
        again.step()
        again.step()
        self.assertEqual(self.machine.count(("cec", "wake")), 1)

    def test_control_file_closed_to_the_group_or_replaced_by_a_folder_is_written_again(self) -> None:
        path = self.box.run_dir / control.FILE_NAME
        path.chmod(0o600)
        self.steps(1)
        self.assertEqual(path.stat().st_mode & 0o777, control.MODE)
        path.unlink()
        path.mkdir()
        (path / "stays").write_text("x", encoding="utf-8")
        self.steps(2)
        self.assertEqual(self.on().show, "face")
        self.assertIn(KIOSK, self.machine.alive)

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

    def test_alarm_that_arrives_while_the_program_fails_stays_on_the_face(self) -> None:
        self.steps(2)
        self.machine.refused.add(MENU)
        self.put(run=MENU)
        until = self.now + 600

        def stop_and_warn(unit: str) -> bool:
            control.update(self.box.run_dir, lambda current: control.with_card(control.to_face(current, self.now), "Leave the house", "fire", until))
            return self.machine.stop(unit)

        self.director.system = replace(self.director.system, stop=stop_and_warn)
        self.steps(1)
        self.assertEqual((self.on().card, self.on().alarm, self.on().card_until), ("Leave the house", "fire", until))

    def test_program_that_ends_under_an_alarm_keeps_the_alarm(self) -> None:
        self.put(run=MENU)
        self.steps(2)
        until = self.now + 600
        self.put(card="Water in the cellar", alarm="water", card_until=until)
        self.machine.alive.discard(MENU)
        self.steps(director.GRACE_SECONDS + 3)
        self.assertEqual((self.on().run, self.on().card, self.on().alarm), ("", "Water in the cellar", "water"))

    def test_new_director_stops_a_program_left_over_from_the_last_one(self) -> None:
        self.machine.alive.add(MENU)
        self.director.sweep()
        self.steps(3)
        self.assertNotIn(MENU, self.machine.alive)
        self.assertIn(KIOSK, self.machine.alive)

    def test_new_director_keeps_the_program_that_has_the_screen(self) -> None:
        self.put(run=MENU)
        self.machine.alive.add(MENU)
        self.director.sweep()
        self.steps(3)
        self.assertEqual((self.machine.count(("stop", MENU)), self.machine.count(("start", MENU))), (0, 0))

    def test_new_director_ends_the_program_it_found_when_no_projector_is_plugged_in(self) -> None:
        self.put(run=MENU)
        self.machine.alive.add(MENU)
        bench.plug(self.folder, "disconnected")
        self.director.sweep()
        self.steps(2)
        self.assertEqual((self.machine.alive, self.on().run), (set(), ""))
        bench.plug(self.folder, "connected")
        self.steps(2)
        self.assertEqual(self.machine.alive, {KIOSK})

    def test_program_that_ended_under_a_locked_folder_is_not_started_again(self) -> None:
        self.put(run=MENU)
        self.steps(director.GRACE_SECONDS + 1)
        self.machine.alive.discard(MENU)
        with bench.held(self.box.run_dir):
            self.steps(2)
        self.steps(4)
        self.assertEqual((self.machine.count(("start", MENU)), self.on().run), (1, ""))
        self.assertIn(KIOSK, self.machine.alive)

    def test_director_that_ends_takes_its_program_and_the_kiosk_along(self) -> None:
        self.put(run=MENU)
        self.steps(2)
        self.director.close()
        self.assertEqual(self.machine.alive, set())
        self.steps(2)
        self.machine.alive.add(KIOSK)
        self.director.close()
        self.assertEqual(self.machine.alive, set())

    def test_program_never_starts_while_the_kiosk_still_holds_the_screen(self) -> None:
        self.steps(3)
        self.machine.stuck.add(KIOSK)
        self.put(run=MENU)
        self.steps(4)
        self.assertEqual(self.machine.count(("start", MENU)), 0)
        self.assertEqual(self.on().run, MENU)
        self.machine.stuck.clear()
        self.steps(2)
        self.assertEqual((self.machine.count(("start", MENU)), self.machine.alive), (1, {MENU}))

    def test_kiosk_never_starts_while_the_program_still_holds_the_screen(self) -> None:
        self.steps(3)
        self.put(run=MENU)
        self.steps(3)
        self.machine.stuck.add(MENU)
        self.put(run="", show="face")
        self.steps(4)
        self.assertEqual((self.machine.count(("start", KIOSK)), self.machine.alive), (1, {MENU}))
        self.machine.stuck.clear()
        self.steps(2)
        self.assertEqual((self.machine.count(("start", KIOSK)), self.machine.alive), (2, {KIOSK}))

    def test_program_whose_start_still_waits_is_called_off_before_the_face_returns(self) -> None:
        self.steps(3)
        self.machine.queued.add(MENU)
        self.put(run=MENU)
        self.steps(director.GRACE_SECONDS + 4)
        self.machine.alive |= self.machine.queued
        self.assertEqual((self.machine.alive, self.on().run), ({KIOSK}, ""))

    def test_off_reaches_the_projector_while_a_program_does_not_stop(self) -> None:
        self.steps(3)
        self.put(run=MENU)
        self.steps(3)
        self.machine.stuck.add(MENU)
        self.put(run="", show="off")
        self.steps(4)
        self.assertEqual((self.machine.count(("cec", "standby")), self.machine.alive), (1, {MENU}))

    def test_state_that_systemd_did_not_tell_counts_as_still_there(self) -> None:
        self.assertEqual([director.holds(word) for word in ("inactive", "failed")], [False, False])
        self.assertTrue(all(director.holds(word) for word in ("", "active", "activating", "deactivating", "reloading", "maintenance")))

    def test_leftover_program_that_does_not_stop_keeps_the_kiosk_away(self) -> None:
        self.machine.alive.add(MENU)
        self.machine.stuck.add(MENU)
        self.director.sweep()
        self.steps(3)
        self.assertEqual(self.machine.count(("start", KIOSK)), 0)
        self.machine.stuck.clear()
        self.steps(2)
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
