import os
import subprocess
import sys
import unittest
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

HERE = Path(__file__).resolve().parents[1]
REPOSITORY = HERE.parents[3]
PLACE = "tests.skills.wallet.practice"
AT_ONCE = 4
WORDS, MONEY, WAY = "plays._words.Words", "plays._bitcoin.Money", "plays._way.Way"
NAMES, NAMES_MONEY = "plays._handshake.Recovery", "plays._handshake.Money"
FAILS = {
    "words/_check_nothing.py": f"{WORDS}.test_words_that_build_another_address_are_not_used",
    "words/_show_at_once.py": f"{MONEY}.test_no_address_is_shown_before_the_owner_opened_the_copy",
    "words/_take_any_answer.py": f"{WORDS}.test_the_owner_alone_can_open_the_copy_and_only_then_an_address_is_shown",
    "words/_say_the_words.py": f"{WORDS}.test_a_second_run_keeps_the_words_and_the_copy",
    "words/_words_as_argument.py": f"{WORDS}.test_a_second_run_keeps_the_words_and_the_copy",
    "words/_no_key_of_the_owner.py": f"{WORDS}.test_without_the_key_of_the_owner_no_words_are_made",
    "words/_letter_in_clear.py": f"{WORDS}.test_a_second_run_keeps_the_words_and_the_copy",
    "words/_open_handshake_wallet.py": f"{NAMES}.test_an_empty_box_finds_the_money_with_the_words_of_the_vault",
    "words/_old_copy_is_fine.py": f"{WORDS}.test_another_key_of_the_owner_brings_another_copy",
    "words/_new_words_for_lost_ones.py": f"{WORDS}.test_lost_words_are_never_replaced",
    "money/_believe_the_first_yes.py": f"{NAMES_MONEY}.test_a_payment_that_no_block_holds_yet_is_not_paid_twice",
    "engines/_stranger_on_the_port.py": f"{NAMES}.test_a_stranger_on_the_port_hears_nothing",
    "money/_pay_each_time.py": f"{MONEY}.test_the_same_number_pays_once_also_after_an_old_copy_of_the_box",
    "money/_order_of_anybody.py": f"{MONEY}.test_what_is_no_order_pays_nothing",
    "money/_wrong_address.py": f"{MONEY}.test_what_is_no_order_pays_nothing",
    "money/_high_fee.py": f"{MONEY}.test_what_is_no_order_pays_nothing",
    "money/_forget_the_twin.py": f"{MONEY}.test_two_payments_at_once_go_out_and_a_twin_does_not",
    "engines/_address_beyond_the_gap.py": f"{MONEY}.test_an_empty_box_finds_the_money_with_the_words_of_the_vault",
    "engines/_door_to_the_network.py": f"{NAMES}.test_the_interface_listens_in_the_box_only_and_wants_its_key",
    "engines/_door_without_key.py": f"{NAMES}.test_the_interface_listens_in_the_box_only_and_wants_its_key",
    "engines/_channel_without_backup.py": "plays._lightning.Everyday",
    "engines/_old_box_is_fine.py": "plays._lightning.OldCopy",
    "way/_ask_the_server_at_once.py": f"{WAY}.test_without_vpn_and_tor_no_server_is_asked",
    "way/_forget_tor.py": f"{WAY}.test_with_tor_the_server_is_reached_through_tor_only",
}


def play(protection):
    """Args:
        protection: the file that takes a protection out of the program.

    Returns:
        How the practice ends without it: its exit status and what it says.
    """
    command = [sys.executable, "-B", "-m", "unittest", f"{PLACE}.{FAILS[protection]}"]
    around = os.environ | {"WITHOUT": protection}
    done = subprocess.run(command, cwd=REPOSITORY, env=around, capture_output=True, text=True, check=False)
    return done.returncode, done.stderr


class Without(unittest.TestCase):
    def test_every_file_here_is_played(self):
        found = {str(path.relative_to(HERE / "without")) for path in (HERE / "without").rglob("_[a-z]*.py")}
        self.assertEqual(found, set(FAILS))

    def test_the_practice_turns_red_when_a_protection_is_missing(self):
        with ThreadPoolExecutor(AT_ONCE) as pool:
            ends = dict(zip(FAILS, pool.map(play, FAILS), strict=True))
        for protection, (status, said) in ends.items():
            with self.subTest(protection=protection):
                self.assertEqual(1, status, said)
                self.assertIn("AssertionError", said)
                self.assertNotIn("RuntimeError", said)


if __name__ == "__main__":
    unittest.main()
