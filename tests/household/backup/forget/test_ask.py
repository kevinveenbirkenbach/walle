import unittest.mock

from tests.household.backup.forget._bench import (
    ADD_MESSAGE,
    BRISA,
    PEOPLE,
    QUILLON,
    WILL,
    ForgetTest,
    forget,
)


class AskTest(ForgetTest):
    def test_a_first_name_that_is_an_ordinary_word_deletes_nothing_by_itself(self):
        self.record(QUILLON, WILL)
        said = ["ich will Tee", "Will noch jemand Tee?", "Will Test kommt am Freitag"]
        db = self.database([], [("group", text) for text in said])
        memory = self.write("memories/USER.md", "Will likes chess\n§\nich will mehr schlafen")
        note = self.write("notes/will.md", "a testament\n")
        self.assert_open(self.withdraw())
        self.assertEqual(self.messages(db), said[:2])
        self.assertEqual(memory.read_text(encoding="utf-8"), "Will likes chess\n§\nich will mehr schlafen")
        self.assertTrue(note.exists())
        left = [path.name for path in (self.data / "people" / QUILLON).iterdir()]
        self.assertEqual(sorted(left), ["ask.json", "ask.txt", "person.json"])
        numbered = [line for line in self.asked().splitlines() if line[:1].isdigit()]
        self.assertEqual(len(numbered), 5)
        self.assertTrue(all("Will " in line for line in numbered[:2]), numbered)
        self.assert_gone(forget.answer(self.data, QUILLON, "1"))
        self.assertEqual(memory.read_text(encoding="utf-8"), "ich will mehr schlafen")
        self.assertEqual((self.messages(db), note.exists()), (said[:2], True))

    def test_the_owner_can_say_all_none_or_numbers(self):
        for places, left in (("all", "bins\n"), ("none", "Quillon a\nQuillon b\nQuillon c\nbins\n"), ("1-2", "Quillon c\nbins\n")):
            with self.subTest(places):
                self.record(QUILLON, PEOPLE[QUILLON])
                notes = self.write("notes/list.md", "Quillon a\nQuillon b\nQuillon c\nbins\n")
                self.assert_open(self.withdraw())
                self.assert_gone(forget.answer(self.data, QUILLON, places))
                self.assertEqual(notes.read_text(encoding="utf-8"), left)

    def test_an_answer_that_makes_no_sense_deletes_nothing(self):
        notes = self.write("notes/list.md", "Quillon a\nQuillon b\n")
        self.assert_open(self.withdraw())
        for places in ("", "0", "3", "2-1", "1,", "yes", "All", "1;2"):
            with self.subTest(places):
                self.assertNotEqual(self.run_script("answer", QUILLON, places).returncode, 0)
                self.assertEqual(notes.read_text(encoding="utf-8"), "Quillon a\nQuillon b\n")
                self.assertTrue(self.asked())
        self.assertEqual(self.run_script("answer", QUILLON, "1,2").returncode, 0)
        self.assertEqual(notes.read_text(encoding="utf-8"), "")

    def test_a_place_that_came_after_the_list_is_a_new_question(self):
        notes = self.write("notes/list.md", "Quillon a\nQuillon b\n")
        self.assert_open(self.withdraw())
        notes.write_text("Quillon a\nQuillon b\nQuillon was here again\n@quillon:example.org\n", encoding="utf-8")
        self.assert_open(forget.answer(self.data, QUILLON, "1"))
        self.assertEqual(notes.read_text(encoding="utf-8"), "Quillon b\nQuillon was here again\n")
        self.assertEqual([line for line in self.asked().splitlines() if line[:1].isdigit()], ["1  notes/list.md: Quillon was here again"])
        self.assert_gone(forget.answer(self.data, QUILLON, "all"))
        self.assertEqual(notes.read_text(encoding="utf-8"), "Quillon b\n")

    def test_a_chosen_place_that_moved_before_the_answer_does_not_stay(self):
        log = self.write("logs/agent.log", "Quillon a\nstart\n")
        self.assert_open(self.withdraw())
        packed = log.rename(log.with_name("agent.log.1"))
        self.assert_open(forget.answer(self.data, QUILLON, "all"))
        self.assertTrue((self.data / "people" / QUILLON / "person.json").exists())
        self.assert_gone(forget.answer(self.data, QUILLON, "all"))
        self.assertEqual(packed.read_text(encoding="utf-8"), "start\n")

    def test_somebody_who_gets_the_same_first_name_before_the_answer_changes_no_choice(self):
        notes = self.write("notes/list.md", "Quillon a\nQuillon b\n")
        self.assert_open(self.withdraw())
        self.record("20261001T000000Z", {"names": ["Quillon Other", "Quillon"], "contacts": []})
        self.assert_gone(forget.answer(self.data, QUILLON, "1"))
        self.assertEqual(notes.read_text(encoding="utf-8"), "Quillon b\n")

    def test_a_power_cut_between_the_two_files_asks_again(self):
        notes = self.write("notes/list.md", "Quillon a\nQuillon b\n")
        self.assert_open(self.withdraw())
        notes.write_text("Quillon b\nQuillon c\n", encoding="utf-8")
        write = forget.write_same_owner

        def cut(path, content):
            if path.name == "ask.json":
                raise OSError("no power")
            write(path, content)

        with unittest.mock.patch.object(forget, "write_same_owner", cut), self.assertRaises(OSError):
            forget.answer(self.data, QUILLON, "1")
        self.assertIn("Quillon c", self.asked())
        self.assertRaises(forget.Refused, forget.answer, self.data, QUILLON, "all")
        self.assertEqual(notes.read_text(encoding="utf-8"), "Quillon b\nQuillon c\n")
        self.assert_open(self.withdraw())

    def test_a_chat_that_quotes_the_whole_list_goes_with_the_answer(self):
        self.write("notes/list.md", "Quillon a\n")
        db = self.database([], [("group", "dinner")])
        self.assert_open(self.withdraw())
        db.execute(ADD_MESSAGE, ("group", self.asked()))
        db.commit()
        self.assert_gone(forget.answer(self.data, QUILLON, "none"))
        self.assertEqual(self.messages(db), ["dinner"])

    def test_two_chats_with_the_same_first_name_are_two_questions(self):
        self.record(QUILLON, WILL)
        chats = [(name, "dm", f"@{name}:example.org", 1, name, "Will", None) for name in ("anna", "bert")]
        db = self.database(chats, [("anna", "hello"), ("bert", "good morning")])
        self.assert_open(self.withdraw())
        self.assertEqual(self.messages(db), ["hello", "good morning"])
        line = next(line for line in self.asked().splitlines() if "@bert:example.org" in line)
        self.assert_gone(forget.answer(self.data, QUILLON, line.split()[0]))
        self.assertEqual(self.messages(db), ["hello"])

    def test_an_address_or_a_name_inside_a_longer_one_belongs_to_somebody_else(self):
        self.record(QUILLON, {"names": ["Will Test"], "contacts": ["will@example.org", "@will"]})
        text = "anna-will@example.org paid\nWill Test-Meier called\n@will:example.org wrote\n"
        notes = self.write("notes/list.md", f"{text}will@example.org paid.\nWill Test called\n")
        self.assert_open(self.withdraw())
        self.assertEqual(notes.read_text(encoding="utf-8"), text)

    def test_a_contact_that_would_take_a_great_part_of_all_chats_is_asked_about(self):
        said = [("home", f"bins {number}") for number in range(40)] + [("group", "dinner")] * 60
        db = self.database([("home", "dm", "@quillon:example.org", 1, "home", None, None)], said)
        self.assert_open(self.withdraw())
        self.assertEqual(len(self.messages(db)), 100)
        self.assert_gone(forget.answer(self.data, QUILLON, "none"))
        self.assertEqual(len(self.messages(db)), 100)

    def test_a_number_that_may_be_a_day_deletes_nothing_by_itself(self):
        for number in ("20261223", "23122026", "12232026", "2026123", "23.12.2026", "202612231830", "20261223183000"):
            with self.subTest(number):
                self.record(QUILLON, {"names": ["Quillon Testmann"], "contacts": [number]})
                diary = self.write(f"notes/{number}.md", "bins\n")
                notes = self.write("notes/list.md", f"{number} dentist\nQuillon Testmann came\n")
                self.assert_open(self.withdraw())
                self.assertTrue(diary.exists())
                self.assertEqual(notes.read_text(encoding="utf-8"), f"{number} dentist\n")
                self.assert_gone(forget.answer(self.data, QUILLON, "all"))
                self.assertFalse(diary.exists())
                self.assertEqual(notes.read_text(encoding="utf-8"), "")

    def test_a_number_that_is_no_day_goes_at_once(self):
        for number in ("quillon14081990", "55512345", "5551234", "20261323", "491713920001", "03023125001", "+49 30 23125 001"):
            with self.subTest(number):
                self.record(QUILLON, {"names": [], "contacts": [number]})
                notes = self.write("notes/list.md", f"{number} called\nbins\n")
                self.assert_gone(self.withdraw())
                self.assertEqual(notes.read_text(encoding="utf-8"), "bins\n")

    def test_a_second_try_keeps_the_day_of_the_first_one(self):
        self.write("notes/list.md", "Quillon a\n")
        self.withdraw()
        self.write("people/withdrawn.csv", f"{QUILLON},2026-09-01\n")
        self.assert_open(self.withdraw())
        self.assertEqual((self.data / "people/withdrawn.csv").read_text(encoding="utf-8"), f"{QUILLON},2026-09-01\n")

    def test_a_name_that_only_looks_like_another_one_is_no_question(self):
        self.record(QUILLON, {"names": ["Jen", "Jo"], "contacts": []})
        self.record(BRISA, {"names": ["Jens Probe"], "contacts": []})
        notes = self.write("notes/list.md", "Jens hates onions\nJen hates tea\nbins\n")
        self.write("notes/jens.md", "likes chess")
        packed = self.table("vectors.db", "body BLOB", [b"\xff\x00jo\x00", b"Jo likes chess"])
        self.assert_open(self.withdraw())
        self.assertNotIn("jens", self.asked().lower())
        self.assert_gone(forget.answer(self.data, QUILLON, "all"))
        self.assertEqual(notes.read_text(encoding="utf-8"), "Jens hates onions\nbins\n")
        self.assertTrue((self.data / "notes/jens.md").exists())
        self.assertEqual(packed(), [b"\xff\x00jo\x00", b""])


if __name__ == "__main__":
    unittest.main()
