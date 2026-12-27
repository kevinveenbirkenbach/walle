import importlib
import unittest.mock

from tests.skills.wallet._wallet import part

vault_door = importlib.import_module("vault_door")
problem, vault = part("problem"), part("safe.vault")
WORDS = "Wallet/practice-bitcoin-words"


class Trouble(Exception):
    pass


class Plugin:
    """Args:
        held: what the KeePass file holds.
    """

    def __init__(self, **held):
        self.held = {vault_door.CONTROL: vault_door.OPEN, **held}
        self.answers = True
        self.forgets = False

    def secret(self, entry):
        if not self.answers or entry not in self.held:
            raise Trouble
        return self.held[entry]

    def set_secrets(self, _actor, values):
        if not self.answers:
            raise Trouble
        if not self.forgets:
            self.held |= values


class Door(unittest.TestCase):
    def setUp(self):
        self.plugin = Plugin()
        self.door = vault_door.Door(self.plugin, Trouble)

    def test_an_entry_counts_as_missing_only_while_the_vault_answers(self):
        self.assertIsNone(self.door.read(WORDS))
        self.plugin.answers = False
        with self.assertRaises(vault_door.Closed):
            self.door.read(WORDS)

    def test_a_vault_that_fails_for_a_moment_never_looks_empty(self):
        self.plugin.held[WORDS] = "kept"
        with unittest.mock.patch.object(self.plugin, "secret", side_effect=[Trouble, vault_door.OPEN, "kept"]):
            self.assertEqual("kept", self.door.read(WORDS))

    def test_words_are_never_replaced(self):
        self.door.add(WORDS, "old")
        for write in (self.door.add, self.door.put):
            with self.assertRaises(vault_door.Closed):
                write(WORDS, "new")
        self.assertEqual("old", self.plugin.held[WORDS])

    def test_what_the_vault_does_not_give_back_is_no_success(self):
        self.plugin.forgets = True
        with self.assertRaises(vault_door.Closed):
            self.door.add(WORDS, "lost")

    def test_a_vault_that_gives_it_back_a_moment_later_took_it(self):
        with unittest.mock.patch.object(self.plugin, "secret", side_effect=[Trouble, "new"]):
            self.door.put("Wallet/practice-steps", "new")

    def test_an_unknown_wish_changes_nothing(self):
        before = dict(self.plugin.held)
        with self.assertRaises(vault_door.Closed):
            vault_door.answer(self.door, {"do": "delete", "entry": WORDS})
        self.assertEqual(before, self.plugin.held)

    def test_the_wallet_says_only_that_the_vault_is_silent(self):
        for command in (["false"], ["no-such-program"], ["echo", "no json"]):
            with self.subTest(command=command), self.assertRaisesRegex(problem.Refused, "does not answer"):
                vault.Vault(command, "practice").read("bitcoin-words")


if __name__ == "__main__":
    unittest.main()
