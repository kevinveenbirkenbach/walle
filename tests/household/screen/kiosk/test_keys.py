from __future__ import annotations

import unittest

from scripts.household.screen import control
from scripts.household.screen.kiosk import keys


class Keyboard(unittest.TestCase):
    def test_every_key_the_command_takes_has_a_press(self) -> None:
        self.assertEqual(set(keys.PRESSES), set(control.KEYS))

    def test_command_presses_the_keys_in_order_with_a_pause_after_each(self) -> None:
        command = keys.command(["down", "enter"])
        self.assertEqual(command[0], keys.TOOL)
        self.assertLess(command.index("Down"), command.index("Return"))
        self.assertEqual(command.count("-s"), 3)

    def test_pause_comes_before_the_first_key(self) -> None:
        command = keys.command(["tab"])
        self.assertLess(command.index("-s"), command.index("-k"))

    def test_back_holds_shift_only_for_its_own_tab(self) -> None:
        command = keys.command(["back", "enter"])
        held, free = command.index("-M"), command.index("-m")
        self.assertLess(held, command.index("Tab"))
        self.assertLess(command.index("Tab"), free)
        self.assertLess(free, command.index("Return"))

    def test_no_command_can_type_text(self) -> None:
        for word in control.KEYS:
            with self.subTest(word=word):
                options = [part for part in keys.command([word])[3:] if part.startswith("-")]
                self.assertLessEqual(set(options), {"-k", "-M", "-m", "-s"})
                self.assertEqual(len(keys.command([word])) - 3, 2 * len(options))

    def test_word_that_names_no_key_is_an_error(self) -> None:
        with self.assertRaises(KeyError):
            keys.command(["hunter2"])
