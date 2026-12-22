import json
import os
import subprocess
import sys
from unittest.mock import patch

from walle_selfcare import lookout

from . import PROGRAM
from .rig import FIRST, SECOND, Rig, example

HOME = "home.example.org"


class Lookout(Rig):
    def setUp(self):
        super().setUp()
        self.table = example("lookout") | {"router": HOME}
        self.memory = lookout.Memory(self.root / "var" / "signs.json")

    def hear(self, **sign):
        """Args:
            sign: fields of the sign; none for a sign from the boot stage.
        """
        checked = lookout.read_sign(json.dumps(sign)) if sign else None
        with self.memory as state:
            lookout.hear(state, checked, self.now)

    def alive(self, boot):
        """Args:
            boot: id of the start that lives.
        """
        self.hear(kind="alive", boot=boot, step="cool", net="ok")

    def watch(self, minutes):
        """Args:
            minutes: how many minutes the second machine looks.

        Returns:
            Minute and text of each message to the owner.
        """
        told = []
        for minute in range(minutes):
            before = len(self.messages())
            lookout.watch(self.memory, self.table, "made-up", self.now)
            told += [(minute, text) for text in self.messages()[before:]]
            self.pass_time(60)
        return told


class Silence(Lookout):
    def test_one_message_after_15_minutes_and_one_when_he_is_back(self):
        for _ in range(6):
            self.alive(FIRST)
            self.assertEqual(self.watch(5), [])
        self.assertEqual([minute for minute, _ in self.watch(300)], [10])
        self.alive(FIRST)
        self.assertEqual([minute for minute, _ in self.watch(5)], [0])
        self.alive(FIRST)
        self.assertEqual(self.watch(5), [])

    def test_back_tells_whether_he_ever_was_off(self):
        texts = []
        for boot in (FIRST, SECOND):
            self.alive(FIRST)
            self.watch(80)
            self.alive(boot)
            texts.append(self.watch(1)[0][1])
        self.assertNotEqual(*texts)
        self.assertNotIn("make why", texts[0])
        self.assertIn("make why", texts[1])

    def test_nothing_before_the_first_sign(self):
        self.assertEqual(self.watch(60), [])

    def test_its_own_sleep_is_not_his_silence(self):
        self.alive(FIRST)
        self.watch(3)
        self.pass_time(7200)
        self.assertEqual([minute for minute, _ in self.watch(30)], [15])

    def test_a_message_that_failed_is_sent_later_and_only_once(self):
        self.alive(FIRST)
        self.write("closed/default", "")
        self.assertEqual(self.watch(20), [])
        (self.root / "closed/default").unlink()
        self.assertEqual(len(self.watch(60)), 1)

    def test_a_server_that_answers_too_late_gets_the_same_number_again(self):
        self.alive(FIRST)
        self.write("late/default", "")
        self.watch(40)
        (self.root / "late/default").unlink()
        self.watch(10)
        numbers = self.read("urls").splitlines()
        self.assertGreater(len(numbers), 2)
        self.assertEqual(len(set(numbers)), 1)

    def test_a_disk_without_room_sends_nothing_again_and_again(self):
        self.alive(FIRST)
        self.watch(14)
        with patch.object(lookout.os, "fsync", side_effect=OSError):
            for _ in range(5):
                self.pass_time(60)
                with self.assertRaises(OSError):
                    self.watch(1)
        self.assertEqual(self.messages(), [])

    def test_a_different_silence_in_the_same_hour_is_told(self):
        self.alive(FIRST)
        self.assertEqual(len(self.watch(20)), 1)
        self.alive(FIRST)
        self.watch(5)
        self.hear(kind="restart", boot=FIRST, cause="planned", told="no")
        self.assertEqual(len(self.watch(20)), 1)

    def test_the_same_silence_in_the_same_hour_waits(self):
        self.alive(FIRST)
        self.assertEqual(len(self.watch(20)), 1)
        self.alive(FIRST)
        self.assertEqual(len(self.watch(1)), 1)
        ((minute, _),) = self.watch(90)
        self.assertGreaterEqual(minute + 1 + 20 - 15, 60)


class Cases(Lookout):
    def told(self):
        """Returns:
            The one message about a silence of twenty minutes.
        """
        ((_, text),) = self.watch(20)
        return text

    def test_he_waits_for_the_passphrase(self):
        self.alive(FIRST)
        self.watch(5)
        for _ in range(3):
            self.hear()
            told = self.watch(5)
        ((_, text),) = told + self.watch(5)
        self.assertIn(lookout.TEXTS["locked"], text)

    def test_he_has_no_power(self):
        self.hear()
        self.alive(FIRST)
        self.assertIn(lookout.TEXTS["power"], self.told())

    def test_without_a_boot_sign_the_passphrase_stays_possible(self):
        self.alive(FIRST)
        self.assertIn(lookout.TEXTS["dark"], self.told())

    def test_the_home_network_is_gone(self):
        self.alive(FIRST)
        self.write(f"gone/{HOME}", "")
        self.assertIn(lookout.TEXTS["network"], self.told())

    def test_his_last_word_is_passed_on_and_proves_nothing(self):
        self.hear(kind="alive", boot=FIRST, step="too hot", net="home")
        text = self.told()
        self.assertIn(lookout.TEXTS["dark"], text)
        self.assertIn(lookout.FELT["too hot"], text)
        self.assertIn(lookout.FELT["home"], text)

    def test_a_trial_of_the_boot_key_while_he_runs_proves_nothing(self):
        self.alive(FIRST)
        self.hear()
        self.watch(5)
        self.alive(FIRST)
        self.assertIn(lookout.TEXTS["dark"], self.told())

    def test_a_shutdown_he_told_himself_is_repeated_only_after_an_hour(self):
        self.alive(FIRST)
        self.hear(kind="off", boot=FIRST, cause="heat", told="yes")
        self.assertEqual([minute for minute, _ in self.watch(120)], [60])

    def test_without_a_router_name_it_does_not_guess(self):
        self.table["router"] = ""
        self.alive(FIRST)
        self.assertIn(lookout.TEXTS["unclear"], self.told())

    def test_a_goodbye_names_the_reason(self):
        for kind, cause, case in (
            ("off", "heat", "heat"),
            ("off", "planned", "off"),
            ("restart", "planned", "restart"),
        ):
            with self.subTest(case):
                self.alive(FIRST)
                self.watch(1)
                self.pass_time(7200)
                self.watch(1)
                self.alive(FIRST)
                self.hear(kind=kind, boot=FIRST, cause=cause, told="no")
                self.alive(FIRST)
                self.assertIn(lookout.TEXTS[case], self.told())
                self.pass_time(7200)

    def test_the_passphrase_is_told_after_the_power_came_back(self):
        self.alive(FIRST)
        self.assertEqual(len(self.watch(20)), 1)
        self.hear()
        ((_, text),) = self.watch(5)
        self.assertIn(lookout.TEXTS["locked"], text)
        self.hear()
        self.assertEqual(self.watch(5), [])

    def test_every_message_names_the_next_step(self):
        for case, text in lookout.TEXTS.items():
            with self.subTest(case):
                self.assertRegex(text, r"make unlock|router|button")


class Listener(Lookout):
    def listen(self, kind, text):
        """Args:
            kind: alive or locked, fixed by the key of the caller.
            text: what comes over the connection.

        Returns:
            Exit status of the program.
        """
        words = [sys.executable, "-m", "walle_selfcare", "hear", kind]
        words += ["--etc", str(self.root / "etc"), "--var", str(self.root / "var")]
        done = subprocess.run(
            words, cwd=PROGRAM, input=text, capture_output=True, text=True, check=False
        )
        return done.returncode

    def test_takes_a_good_sign(self):
        sign = {"kind": "alive", "boot": FIRST, "step": "cool", "net": "ok"}
        self.assertEqual(self.listen("alive", json.dumps(sign)), 0)
        with self.memory as state:
            self.assertEqual(state["alive"]["boot"], FIRST)

    def test_the_boot_key_can_only_say_locked(self):
        sign = {"kind": "alive", "boot": FIRST, "step": "cool", "net": "ok"}
        self.assertEqual(self.listen("locked", json.dumps(sign)), 0)
        with self.memory as state:
            self.assertIsNone(state["alive"])
            self.assertIsNotNone(state["locked"])

    def test_refuses_anything_else(self):
        good = {"kind": "alive", "boot": FIRST, "step": "cool", "net": "ok"}
        for bad in (
            "",
            "[]",
            "x" * 100_000,
            json.dumps(good | {"kind": "owner"}),
            json.dumps(good | {"boot": "../../etc"}),
            json.dumps(good | {"step": ["cool"]}),
            json.dumps({key: good[key] for key in ("kind", "boot")}),
        ):
            with self.subTest(bad[:40]):
                self.assertNotEqual(self.listen("alive", bad), 0)
        self.assertFalse(os.path.exists(self.root / "var" / "signs.json"))

    def test_does_not_wait_forever_for_a_caller_who_says_nothing(self):
        code = "import sys, walle_selfcare.__main__ as m; m.HEAR_SECONDS = 1; sys.exit(m.main())"
        words = [
            sys.executable,
            "-c",
            code,
            "hear",
            "alive",
            "--etc",
            "/",
            "--var",
            "/",
        ]
        with subprocess.Popen(words, cwd=PROGRAM, stdin=subprocess.PIPE) as listener:
            self.assertNotEqual(listener.wait(timeout=20), 0)

    def test_a_damaged_memory_begins_anew(self):
        self.write("var/signs.json", '{"alive": ')
        self.alive(FIRST)
        self.assertEqual(len(self.watch(20)), 1)
