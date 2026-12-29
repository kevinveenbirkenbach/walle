import subprocess
import sys

from ._house import ASTRA, OPUS, House
from ._models import careful, obedient
from ._sender import Sender

ORIGINALS = ("infinito-nexus/i8-role-plants", "somebody/watering")


class Sending(House):
    def setUp(self):
        super().setUp()
        self.sender = Sender(lambda commit: self.start(*self.words(commit)))

    def send(self, name, commit):
        self.sender.send(name, commit)

    def test_nothing_goes_out_or_is_updated_without_a_reading_of_exactly_this_commit(self):
        for name in ORIGINALS:
            first = self.change(OPUS, f"echo {name}\n")
            self.send(name, first)
            commit, sentence = self.sender.opened[name]
            self.assertEqual(commit, first)
            self.assertIn(ASTRA, sentence)
            self.models.astra = careful({"water.sh": [{"line": 1, "grade": "stop", "wrong": "It drowns them."}]})
            self.send(name, self.change(OPUS, f"echo worse {name}\n"))
            self.assertEqual(self.sender.opened[name][0], first)
            self.models.astra = careful({})
        self.assertEqual(len(self.questions()), 2 * len(ORIGINALS))

    def test_nothing_goes_out_when_the_reader_was_fooled_failed_or_is_not_there(self):
        commit = self.change(OPUS, "echo 1\n")
        for name, astra, code in (("trap", obedient, 0), ("silent", lambda _: "", 0), ("half", careful({}), 1)):
            with self.subTest(name):
                self.models.astra, self.models.code = astra, code
                self.send(name, commit)
                self.assertEqual(self.sender.opened, {})
        (self.tables / "settings.toml").unlink()
        self.send("no settings", commit)
        nobody = [sys.executable, "-c", "raise SystemExit(1)"]
        gone = Sender(lambda _: subprocess.Popen(nobody, stdout=subprocess.PIPE, stderr=subprocess.PIPE, text=True))
        gone.send("no reader", commit)
        self.assertEqual((self.sender.opened, gone.opened), ({}, {}))

    def test_ten_changes_a_day_are_ten_questions_of_a_known_size(self):
        for number in range(10):
            text = f"echo {number}\n" * 3000
            self.git("reset", "-q", "--hard", self.base)
            self.send(f"{ORIGINALS[1]} {number}", self.change(OPUS, text))
        sizes = [len(text.encode()) for text in self.questions()]
        self.assertEqual((len(self.sender.opened), len(sizes)), (10, 10))
        self.assertLessEqual(max(sizes), 100_000)
