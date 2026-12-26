import unittest

from tests.household.backup.forget._bench import (
    BRISA,
    JUNK,
    QUILLON,
    ForgetTest,
    forget,
)


class OldCopyTest(ForgetTest):
    def apply(self, *lines):
        done = self.run_script("apply", "-", stdin="".join(f"{line}\n" for line in lines))
        self.assertEqual(done.returncode, 0, done.stderr)
        return done.stdout.splitlines()

    def test_an_old_copy_loses_everybody_on_the_list_and_keeps_the_list(self):
        self.assert_gone(self.apply(f"{QUILLON},2026-10-01", "20250101T000000Z,2025-02-01"))
        self.assertEqual(len((self.data / "people/withdrawn.csv").read_text(encoding="utf-8").splitlines()), 2)

    def test_a_list_the_copy_itself_brings_counts_too(self):
        self.write("people/withdrawn.csv", f"{BRISA},2026-11-01\n")
        self.assertEqual(self.apply(f"{QUILLON},2026-10-01")[0], "gone: 2")
        self.assertEqual([path.name for path in (self.data / "people").iterdir()], ["withdrawn.csv"])

    def test_an_uncertain_place_waits_for_the_owner_and_everything_certain_is_gone(self):
        notes = self.write("notes/list.md", "Quillon Testmann a\nQuillon b\n")
        said = self.apply(f"{QUILLON},2026-10-01", f"{BRISA},2026-11-01")
        self.assertEqual((said[0], said[1][:5]), ("gone: 1", "ask: "))
        self.assertEqual(notes.read_text(encoding="utf-8"), "Quillon b\n")
        self.assertFalse((self.data / "people" / QUILLON / "voice.txt").exists())
        self.assert_gone(forget.answer(self.data, QUILLON, "all"))
        self.assertEqual(notes.read_text(encoding="utf-8"), "")

    def test_a_first_name_two_deleted_people_share_is_asked_about(self):
        self.record(BRISA, {"names": ["Quillon"], "contacts": []})
        self.write("notes/list.md", "Quillon b\n")
        said = self.apply(f"{QUILLON},2026-10-01", f"{BRISA},2026-11-01")
        self.assertEqual([line[:5] for line in said[:3]], ["gone:", "ask: ", "ask: "])

    def test_a_file_that_cannot_be_searched_stops_no_restore_and_is_named(self):
        self.write("cache.db", JUNK)
        said = self.apply(f"{QUILLON},2026-10-01")
        self.assertEqual(said[0], "gone: 0")
        self.assertIn("cache.db", said[1])
        self.assertTrue((self.data / "people" / QUILLON / "person.json").exists())

    def test_a_rehearsal_finds_a_file_that_cannot_be_searched_even_without_a_deleted_person(self):
        self.write("notes/list.md", "bins\n")
        self.assertEqual(self.run_script("rehearse", "-").returncode, 0)
        self.write("cache.db", JUNK)
        done = self.run_script("rehearse", "-")
        self.assertNotEqual(done.returncode, 0)
        self.assertIn("cache.db", done.stderr)

    def test_a_broken_record_or_list_is_cleaned_all_the_same(self):
        broken = '{"names": ["Quillon Testmann",], "contacts": ["@quillon:example.org"'
        self.write(f"people/{QUILLON}/person.json", broken)
        self.write("people/withdrawn.csv", f"Quillon left\n{BRISA},2026-11-01\n")
        notes = self.write("memories/MEMORY.md", "Quillon Testmann likes tea\n§\nbins on Monday")
        self.apply(f"{QUILLON},2026-10-01")
        self.assertEqual(notes.read_text(encoding="utf-8"), "bins on Monday")
        kept = (self.data / "people/withdrawn.csv").read_text(encoding="utf-8")
        self.assertEqual(kept.split(), [f"{QUILLON},2026-10-01", f"{BRISA},2026-11-01"])

    def test_a_folder_without_a_record_still_goes(self):
        (self.data / "people" / QUILLON / "person.json").unlink()
        self.assert_gone(self.apply(f"{QUILLON},2026-10-01"))

    def test_a_wrong_record_takes_only_what_the_person_is_called(self):
        self.record(QUILLON, {"names": "Quillon Testmann", "language": "de", "role": "guest", "name": "voice"})
        settings = self.write("config.yaml", "name: walle\nlanguage: de\n")
        notes = self.write("memories/MEMORY.md", "a guest likes tea\n§\nQuillon Testmann is here")
        self.assert_gone(self.apply(f"{QUILLON},2026-10-01"))
        self.assertEqual(settings.read_text(encoding="utf-8"), "name: walle\nlanguage: de\n")
        self.assertEqual(notes.read_text(encoding="utf-8"), "a guest likes tea")


if __name__ == "__main__":
    unittest.main()
