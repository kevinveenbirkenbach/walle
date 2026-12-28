import contextlib
import gzip
import sqlite3
import sys
import unittest.mock

from tests.household.backup.forget._bench import (
    ADD_MESSAGE,
    BRISA,
    JUNK,
    QUILLON,
    ForgetTest,
    forget,
)
from tests.household.backup.inside import _sync_list


class UnreadableTest(ForgetTest):
    def test_a_text_with_a_broken_letter_loses_the_name_and_keeps_every_other_byte(self):
        cut = "für".encode()[:2]
        log = self.write("logs/chat.log", b"Quillon Testmann wrote\nbins " + cut)
        self.record(QUILLON, {"names": ["Quillon Testmann", "Jörg Übel"], "contacts": []})
        old = self.write("notes/old.txt", "Jörg Übel kommt\nTee für alle\n".encode("latin-1"))
        self.assert_gone(self.withdraw())
        self.assertEqual(log.read_bytes(), b"bins " + cut)
        self.assertEqual(old.read_bytes(), "Tee für alle\n".encode("latin-1"))

    def test_a_file_nobody_can_search_is_named(self):
        papers = [self.write(f"papers/{name}.pdf", b"%PDF\x00Quillon") for name in ("plan", "bill")]
        packed = self.write("logs/old.log.gz", gzip.compress(b"bins " * 900)[:20])
        self.write("runtime/node.bin", b"\x7fELF\x00")
        self.write(f"people/{BRISA}/consent.ogg", b"OggS\x00")
        said = "\n".join(self.withdraw())
        for path in (*papers, packed):
            self.assertIn(str(path.relative_to(self.data)), said)
            self.assertTrue(path.exists())
        self.assertNotIn("node.bin", said)
        self.assertNotIn("consent.ogg", said)

    def test_the_sync_list_of_nextcloud_is_named_and_stays_as_it_is(self):
        path = self.write("nextcloud/.sync_6d4bee4d9df5.db", b"")
        _sync_list.fill(path)
        before = path.read_bytes()
        for number in range(9):
            self.write(f"nextcloud/{number}.pdf", b"%PDF\x00")
        forget.rehearse(self.data, "")
        said = self.withdraw()
        self.assert_gone(said)
        self.assertIn(str(path.relative_to(self.data)), "\n".join(said))
        self.assertEqual(path.read_bytes(), before)

    def test_the_sync_list_is_known_while_the_client_holds_it(self):
        path = self.write("nextcloud/.sync_6d4bee4d9df5.db", b"")
        _sync_list.fill(path)
        with contextlib.closing(sqlite3.connect(path, isolation_level=None)) as client:
            client.execute("BEGIN EXCLUSIVE")
            said = self.withdraw()
        self.assert_gone(said)
        self.assertIn(str(path.relative_to(self.data)), "\n".join(said))

    def test_a_file_that_is_only_named_like_the_sync_list_loses_the_name(self):
        text = self.write("notes/.sync_6d4bee4d9df5.db", "Quillon Testmann wrote\nbins\n")
        rows = self.table(".sync_0a1b2c3d4e5f.db", "body TEXT", ["Quillon Testmann wrote", "bins"])
        said = self.withdraw()
        self.assert_gone(said)
        self.assertNotIn(".sync_", "\n".join(said))
        self.assertEqual(text.read_text(encoding="utf-8"), "bins\n")
        self.assertNotIn("Quillon", str(rows()))

    def test_a_long_file_is_named_and_not_looked_through(self):
        name = "Quillon Testmann wrote\n"
        many, one = "bins on Friday\n" * (3 << 20), "Quillon " * (5 << 20)
        packed = {
            "logs/many.log.gz": gzip.compress((many + name).encode(), 1),
            "logs/one.log.gz": gzip.compress((one + name).encode(), 1),
            "skills/tool.log.gz": gzip.compress((many + name).encode(), 1),
        }
        long = {"logs/chat.log": (many + name).encode(), **packed}
        for path, content in long.items():
            self.write(path, content)
        early = self.write("logs/early.log.gz", gzip.compress((name + many).encode(), 1))
        said = self.withdraw()
        self.assert_open(said)
        (line,) = [line for line in said if "logs/chat.log" in line]
        self.assertIn("skills/tool.log.gz", line)
        for path, content in long.items():
            self.assertEqual(path in line, path not in self.asked())
            self.assertEqual((self.data / path).read_bytes(), content)
        self.assertFalse(early.exists())

    def test_nobody_is_gone_before_the_owner_decided_about_a_long_packed_file(self):
        self.enterContext(unittest.mock.patch.object(sys.modules["traces"], "MOST", 100))
        for answer, left in (("none", True), ("all", False)):
            with self.subTest(answer):
                self.record(QUILLON, {"names": ["Quillon Testmann", "Quillon"], "contacts": []})
                log = self.write("logs/old.log.gz", gzip.compress(b"Quillon came\n" + b"bins\n" * 40 + b"Quillon Testmann wrote"))
                self.assert_open(self.withdraw())
                self.assertIn("Quillon came", self.asked())
                self.assert_gone(forget.answer(self.data, QUILLON, answer))
                self.assertEqual(log.exists(), left)

    def test_an_answer_counts_only_for_the_long_packed_file_it_was_given_for(self):
        self.enterContext(unittest.mock.patch.object(sys.modules["traces"], "MOST", 100))
        for answer in ("all", "none"):
            with self.subTest(answer):
                self.record(QUILLON, {"names": ["Quillon Testmann", "Quillon"], "contacts": []})
                log = self.write("logs/old.log.gz", gzip.compress(b"bins\n" * 40))
                self.assert_open(self.withdraw())
                self.write("logs/old.log.gz", gzip.compress(b"tea\n" * 60))
                self.assert_open(forget.answer(self.data, QUILLON, answer))
                self.assertTrue(log.exists())

    def test_a_line_that_is_cut_counts_up_to_its_last_whole_word(self):
        self.enterContext(unittest.mock.patch.object(sys.modules["traces"], "MOST", 100))
        whole = self.write("logs/whole.log.gz", gzip.compress(b"Quillon Testmann wrote " + b"x" * 120))
        cut = self.write("logs/cut.log.gz", gzip.compress(b"x" * 83 + b" Quillon Testmannsen wrote"))
        self.assert_open(self.withdraw())
        self.assertFalse(whole.exists())
        self.assertTrue(cut.exists())

    def test_a_long_packed_file_is_no_fault_in_a_rehearsal(self):
        self.enterContext(unittest.mock.patch.object(sys.modules["traces"], "MOST", 100))
        log = self.write("logs/old.log.gz", gzip.compress(b"bins\n" * 40))
        forget.rehearse(self.data, "")
        self.assertTrue(log.exists())
        self.assertEqual({path.name for path in (self.data / "people").iterdir()}, {QUILLON, BRISA, "withdrawn.csv"})

    def test_the_files_a_database_keeps_beside_it_are_no_riddle(self):
        db = self.database([], [("group", "Quillon Testmann wrote"), ("group", "dinner")])
        db.execute("PRAGMA journal_mode = WAL")
        db.execute(ADD_MESSAGE, ("group", "bins"))
        db.commit()
        said = self.withdraw()
        self.assertNotIn("state.db", "\n".join(said))
        self.assertEqual(self.messages(db), ["dinner", "bins"])

    def test_deleted_words_that_stay_beside_a_database_are_a_failure(self):
        db = self.database([], [("group", "Quillon Testmann wrote"), ("group", "dinner")])
        db.execute("PRAGMA journal_mode = WAL")
        db.execute("BEGIN")
        self.messages(db)
        hurry = unittest.mock.patch.object(sys.modules["traces"], "BUSY", 0.1)
        with hurry, self.assertRaisesRegex(forget.Refused, "state.db"):
            self.withdraw()
        db.commit()
        self.assert_gone(self.withdraw())
        self.assertNotIn(b"Quillon", (self.data / "state.db-wal").read_bytes())

    def test_packed_logs_that_name_the_person_go_and_a_first_name_is_a_question(self):
        logs = {"one": "Quillon Testmann wrote", "two": "nobody wrote", "three": "Quillon wrote"}
        for name, text in logs.items():
            self.write(f"logs/{name}.log.2.gz", gzip.compress(text.encode()))
        self.assert_open(self.withdraw())
        left = sorted(path.name for path in (self.data / "logs").iterdir())
        self.assertEqual(left, ["three.log.2.gz", "two.log.2.gz"])
        self.assert_gone(forget.answer(self.data, QUILLON, "all"))
        self.assertEqual([path.name for path in (self.data / "logs").iterdir()], ["two.log.2.gz"])

    def test_the_owner_reads_every_line_of_a_packed_log_that_may_name_the_person(self):
        came = [f"Quillon came {number}" for number in range(40)]
        long = f"start {'a' * 300} Quillon left {'b' * 300} end"
        self.write("logs/agent.log.2.gz", gzip.compress("\n".join([*came, "nobody wrote", long]).encode()))
        self.assert_open(self.withdraw())
        shown = self.asked()
        self.assertEqual([line for line in came if line not in shown], [])
        self.assertIn("Quillon left", shown)
        for word in ("nobody", "start", "end"):
            self.assertNotIn(word, shown)

    def test_a_database_that_cannot_be_searched_is_named_and_the_next_try_ends_the_work(self):
        broken = self.write("cache.db", JUNK)
        notes = self.write("notes/plan.md", "tea for Quillon Testmann\nbins\n")
        done = self.run_script("withdraw", QUILLON)
        self.assertNotEqual(done.returncode, 0)
        self.assertIn("cache.db", done.stderr)
        self.assertEqual(notes.read_text(encoding="utf-8"), "bins\n")
        self.assertTrue((self.data / "people" / QUILLON / "person.json").exists())
        broken.unlink()
        self.assert_gone(self.run_script("withdraw", QUILLON).stdout.splitlines())

    def test_every_answer_says_that_the_database_server_was_not_searched(self):
        self.assertIn("PostgreSQL", self.run_script("withdraw", QUILLON).stdout)
        self.assertIn("PostgreSQL", self.run_script("apply", "-", stdin=f"{BRISA},2026-10-01\n").stdout)


if __name__ == "__main__":
    unittest.main()
