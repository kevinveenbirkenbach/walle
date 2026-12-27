import json
import unittest

from tests.skills.wallet.practice._town import OWN_KEY, SHARED, STATE, Play, line_of


class Words(Play):
    def test_without_the_key_of_the_owner_no_words_are_made(self):
        box = self.new_box()
        for key in ("", "AGE-SECRET-KEY-1QQQ", self.owner.public[:-1]):
            box.set(owner_key=key)
            said = self.refused(box, "open", "bitcoin")
            self.assertIn("age1", said)
        box.ask_vault(do="prepare")
        self.assertIsNone(box.in_vault("bitcoin-words"))

    def test_the_owner_alone_can_open_the_copy_and_only_then_an_address_is_shown(self):
        box = self.new_box()
        said = self.done(box, "open", "bitcoin")
        record = json.loads(box.in_vault("bitcoin-words"))
        self.assertNotIn(record["first"], said)
        self.assertIn("sealed copy", self.refused(box, "address", "bitcoin"))
        copy = box.run("cat", f"{SHARED}/walle-wallet-practice-bitcoin-words.age").stdout
        self.assertIsNone(self.owner.unlock(copy, self.owner.other_key()[0]))
        letter = self.owner.unlock(copy, OWN_KEY)
        self.assertNotIn(record["first"], letter)
        self.assertIn("PLAY MONEY", letter)
        first = self.owner.first_address(line_of(letter, "Words"))
        self.assertEqual(record["first"], first)
        self.assertNotIn(first, self.refused(box, "opened", "bitcoin", "bcrt1qwrong"))
        self.assertIn("play money", self.done(box, "opened", "bitcoin", first))

    def test_a_second_run_keeps_the_words_and_the_copy(self):
        box = self.new_box()
        self.done(box, "open", "bitcoin")
        words, copy = box.in_vault("bitcoin-words"), box.run("sha256sum", f"{SHARED}/walle-wallet-practice-bitcoin-words.age").stdout
        self.done(box, "open", "bitcoin")
        self.assertEqual(words, box.in_vault("bitcoin-words"))
        self.assertEqual(copy, box.run("sha256sum", f"{SHARED}/walle-wallet-practice-bitcoin-words.age").stdout)

    def test_another_key_of_the_owner_brings_another_copy(self):
        box = self.new_box()
        first = self.open_wallet(box, "bitcoin")
        key, public = self.owner.other_key()
        box.set(owner_key=public)
        self.assertIn("sealed copy", self.refused(box, "address", "bitcoin"))
        self.assertIn("key of today", self.refused(box, "opened", "bitcoin", first))
        self.assertIn("ready", self.done(box, "open", "bitcoin"))
        letter = self.owner.unlock(self.copy(box, "bitcoin-words"), key)
        self.assertIsNotNone(letter, "the new key does not open the copy")
        self.assertEqual(json.loads(box.in_vault("bitcoin-words"))["words"], line_of(letter, "Words"))
        self.assertIn("is open", self.done(box, "opened", "bitcoin", first))

    def test_lost_words_are_never_replaced(self):
        box = self.new_box()
        self.done(box, "open", "bitcoin")
        entry = ("/cloud/walle.kdbx", "Wallet/practice-bitcoin-words")
        box.run("keepassxc-cli", "rm", *entry, given="the key of the vault\n")
        self.assertIsNone(box.in_vault("bitcoin-words"))
        self.assertIn("lost the words", self.refused(box, "open", "bitcoin"))
        self.assertIsNone(box.in_vault("bitcoin-words"))

    def test_words_that_build_another_address_are_not_used(self):
        box = self.new_box()
        self.done(box, "open", "bitcoin")
        record = json.loads(box.in_vault("bitcoin-words"))
        box.run("python3", "-B", "/practice/_spoil.py", "bitcoin", given=json.dumps(record | {"first": "bcrt1qother"}))
        self.assertIn("another address", self.refused(box, "open", "bitcoin"))

    def test_a_vault_that_does_not_answer_never_leads_to_new_words(self):
        box = self.new_box()
        self.done(box, "open", "bitcoin")
        words = box.in_vault("bitcoin-words")
        box.run("touch", "/practice/vault-is-down")
        self.assertIn("vault", self.refused(box, "open", "bitcoin"))
        box.run("rm", "/practice/vault-is-down")
        self.assertEqual(words, box.in_vault("bitcoin-words"))


class CutOff(Play):
    def test_a_run_that_was_cut_off_loses_no_words(self):
        box = self.new_box()
        kept = None
        for seconds in ("0.5", "2", "3", "4", "5", "6", "7", "8", "9"):
            box.attempt("timeout", "--signal=KILL", seconds, "walle-wallet", "open", "bitcoin")
            box.ask_vault(do="prepare")
            found = box.in_vault("bitcoin-words")
            if kept:
                self.assertEqual(kept, found)
            kept = found
        self.done(box, "open", "bitcoin")
        self.assertEqual(json.loads(box.in_vault("bitcoin-words"))["words"], line_of(self.letter(box, "bitcoin-words"), "Words"))

    def test_a_missing_folder_stops_the_copy_and_keeps_the_words(self):
        box = self.new_box()
        box.run("mv", SHARED, f"{SHARED}.away")
        self.assertIn("folder", self.refused(box, "open", "bitcoin"))
        words = box.in_vault("bitcoin-words")
        box.run("mv", f"{SHARED}.away", SHARED)
        self.done(box, "open", "bitcoin")
        self.assertEqual(words, box.in_vault("bitcoin-words"))
        self.assertEqual("", box.run("find", STATE, "-perm", "/o+rw", "-type", "f").stdout)


if __name__ == "__main__":
    unittest.main()
