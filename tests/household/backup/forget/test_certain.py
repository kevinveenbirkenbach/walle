import json
import tempfile
import unittest
import unittest.mock
from pathlib import Path

from tests.household.backup.forget._bench import (
    ADD_ROUTE,
    BRISA,
    CHAT,
    QUILLON,
    STILL_FOUND,
    ForgetTest,
    forget,
)


def contents(folder):
    """Args:
        folder: where to look.

    Returns:
        Every path below it, with the bytes of each file.
    """
    return {path: path.read_bytes() if path.is_file() else None for path in folder.rglob("*")}


class CertainTest(ForgetTest):
    def test_what_names_the_person_goes_and_the_others_stay(self):
        memory = self.write(
            "memories/USER.md", "Quillon Testmann likes tea\nnever on Mondays\n§\nBrisa has plants\n§\nBins on Friday"
        )
        directory = self.write(
            "channels.json", json.dumps([{"id": "@quillon:example.org"}, {"id": "@brisa:example.org"}])
        )
        self.assert_gone(self.withdraw())
        self.assertTrue((self.data / "people" / BRISA / "voice.txt").exists())
        self.assertEqual(memory.read_text(encoding="utf-8"), "Brisa has plants\n§\nBins on Friday")
        self.assertEqual(json.loads(directory.read_text(encoding="utf-8"))[1], {"id": "@brisa:example.org"})
        self.assertNotIn("quillon", directory.read_text(encoding="utf-8").lower())

    def test_only_two_dates_stay_in_the_list(self):
        self.run_script("withdraw", QUILLON)
        text = (self.data / "people/withdrawn.csv").read_text(encoding="utf-8")
        self.assertRegex(text, rf"^{QUILLON},\d{{4}}-\d{{2}}-\d{{2}}\n$")

    def test_chats_with_the_person_go_whole_and_group_chats_lose_what_names_them(self):
        db = self.database(
            [
                ("own", "dm", "@quillon:example.org", 1, "dm:@quillon:example.org", "Quillon", '{"name": "Quillon"}'),
                ("number", "dm", None, 4910000001, "dm:x", None, None),
                ("other", "dm", "@brisa:example.org", 2, "dm:@brisa:example.org", "Brisa", None),
                ("group", "group", None, 3, "g", None, '{"last": "Quillon Testmann", "count": 3}'),
            ],
            [
                ("own", "good morning"),
                ("number", "hello"),
                ("other", "bins"),
                ("group", "Quillon Testmann has a key"),
                ("group", "dinner"),
            ],
        )
        routes = [("@quillon:example.org", "a"), ("Quillon Testmann", "b"), ("x", "c")]
        db.executemany(ADD_ROUTE, routes)
        db.commit()
        self.assert_gone(self.withdraw())
        self.assertEqual(self.messages(db), ["bins", "dinner"])
        self.assertEqual(db.execute(STILL_FOUND).fetchone(), (0,))
        self.assertEqual(db.execute(CHAT, ("other",)).fetchone(), ("@brisa:example.org", None))
        self.assertEqual(json.loads(db.execute(CHAT, ("group",)).fetchone()[1])["count"], 3)
        self.assertEqual(db.execute("PRAGMA integrity_check").fetchone(), ("ok",))
        raw = b"".join(path.read_bytes() for path in self.data.glob("state.db*")).lower()
        self.assertNotIn(b"quillon", raw)
        self.assertNotIn(b"4910000001", raw)

    def test_programs_and_settings_survive_a_name_that_is_a_common_word_and_are_named(self):
        self.record(QUILLON, {"names": ["Mark", "Mark Test"], "contacts": ["@mark:example.org"]})
        skill = self.write("skills/tidy/SKILL.md", "Mark every box.\nAsk Mark Test first.\n")
        settings = self.write("config.yaml", 'mark: true\nallowed:\n  - "@mark:example.org"\nowner: Mark Test\n')
        said = self.withdraw()
        self.assert_gone(said)
        self.assertEqual(skill.read_text(encoding="utf-8"), "Mark every box.\n")
        self.assertEqual(settings.read_text(encoding="utf-8").splitlines()[::3], ["mark: true", "owner: deleted"])
        self.assertNotIn("@mark", settings.read_text(encoding="utf-8"))
        self.assertTrue([line for line in said if line.startswith("look yourself") and line.endswith(": skills")])

    def test_file_names_word_endings_and_packed_values_count_too(self):
        for name in ("notes/Quillon_Testmann.md", "notes/Quillon Testmann.txt", "notes/Quillon Testmann/games.md"):
            self.write(name, "likes tea")
        letter = self.write("notes/list.md", "Quillon Testmanns Geburtstag\nQuillon Testmann's key\nbins\n")
        packed = self.table("vectors.db", "body BLOB", [b"\xff\x00Quillon Testmann\x00", b"\xff\x00bins"])
        calls = self.table("calls.db", "number INTEGER PRIMARY KEY", [4910000001, 4910000002])
        self.assert_gone(self.withdraw())
        self.assertEqual([path.name for path in (self.data / "notes").iterdir()], ["list.md"])
        self.assertEqual(letter.read_text(encoding="utf-8"), "bins\n")
        self.assertEqual((packed(), calls()), ([b"", b"\xff\x00bins"], [4910000002]))

    def test_somebody_with_the_same_first_name_keeps_everything(self):
        other = self.record(BRISA, {"names": ["quillon", "Quillon Other"], "contacts": []})
        record = other.read_text(encoding="utf-8")
        kept = "Quillon Other likes tea\n§\nQuillon is allergic"
        notes = self.write("memories/MEMORY.md", f"{kept}\n§\nQuillon Testmann left")
        said = self.withdraw()
        self.assert_gone(said)
        self.assertIn("somebody else has 1 names", "\n".join(said))
        self.assertEqual((other.read_text(encoding="utf-8"), notes.read_text(encoding="utf-8")), (record, kept))

    def test_a_contact_two_people_share_deletes_nothing_of_the_other(self):
        self.record(BRISA, {"names": ["Brisa"], "contacts": ["4910000001"]})
        notes = self.write("notes/phone.md", "4910000001 is the phone of Brisa\n")
        self.assert_gone(self.withdraw())
        self.assertEqual(notes.read_text(encoding="utf-8"), "4910000001 is the phone of Brisa\n")

    def test_a_link_out_of_the_data_is_never_followed(self):
        with tempfile.TemporaryDirectory() as outside:
            target = Path(outside, "note.txt")
            target.write_text("Quillon Testmann\n", encoding="utf-8")
            (self.data / "link.txt").symlink_to(target)
            (self.data / "folder").symlink_to(outside)
            film = Path(outside, "videos", "film.mp4")
            film.parent.mkdir()
            film.write_bytes(b"film")
            (self.data / "cache").symlink_to(outside)
            self.assert_gone(self.withdraw())
            self.assertEqual(target.read_text(encoding="utf-8"), "Quillon Testmann\n")
            self.assertTrue(film.is_file())

    def test_a_person_whose_folder_is_a_link_deletes_nothing_behind_it(self):
        for name in (f"people/{QUILLON}", "people"):
            with self.subTest(name), tempfile.TemporaryDirectory() as outside:
                place = self.data / name
                real = place.rename(Path(outside, "real"))
                place.symlink_to(real)
                before = contents(real)
                for args, stdin in ((("withdraw", QUILLON), ""), (("apply", "-"), f"{QUILLON},2026-10-01\n")):
                    done = self.run_script(*args, stdin=stdin)
                    self.assertNotEqual(done.returncode, 0)
                    self.assertIn("is a link", done.stderr)
                self.assertEqual(contents(real), before)
                place.unlink()
                real.rename(place)

    def test_wrong_input_changes_nothing_and_fails(self):
        before = contents(self.data)
        for args, stdin in (
            (("withdraw", "20200101T000000Z"), ""),
            (("withdraw", "../../etc"), ""),
            (("answer", QUILLON, "all"), ""),
            (("apply", "-"), f"{QUILLON},2026-10-01,Quillon\n"),
        ):
            with self.subTest(args):
                self.assertNotEqual(self.run_script(*args, stdin=stdin).returncode, 0)
                self.assertEqual(contents(self.data), before)

    def test_a_wrong_record_stops_before_anything_is_deleted(self):
        text = "a cat\n§\nQuillon Testmann is here"
        notes = self.write("memories/MEMORY.md", text)
        for record in (
            "{broken",
            '{"names": "Quillon Testmann", "contacts": []}',
            '{"name": ["Quillon Testmann"], "contacts": []}',
            '{"names": ["Quillon Testmann"], "contacts": [4910000001]}',
        ):
            with self.subTest(record):
                self.write(f"people/{QUILLON}/person.json", record)
                self.assertNotEqual(self.run_script("withdraw", QUILLON).returncode, 0)
                self.assertTrue((self.data / "people" / QUILLON / "voice.txt").exists())
                self.assertFalse((self.data / "people/withdrawn.csv").exists())
                self.assertEqual(notes.read_text(encoding="utf-8"), text)

    def test_somebody_who_gave_no_name_can_go_too(self):
        self.record(QUILLON, {"names": [], "contacts": []})
        said = self.withdraw()
        self.assert_gone(said)
        self.assertIn("names nobody", "\n".join(said))

    def test_nobody_is_added_behind_a_folder_that_is_a_link(self):
        people = self.data / "people"
        people.rename(self.data / "real")
        forever = unittest.mock.patch.object(forget.time, "sleep", side_effect=AssertionError("it would try for ever"))
        for place in ("nowhere", "real"):
            with self.subTest(place), forever:
                people.symlink_to(self.data / place)
                with self.assertRaisesRegex(forget.Refused, f"{people} is a link"):
                    forget.add(self.data)
                people.unlink()
        self.assertFalse((self.data / "nowhere").exists())
        self.assertEqual({path.name for path in (self.data / "real").iterdir()}, {QUILLON, BRISA})

    def test_two_people_never_share_a_time_of_consent(self):
        first, second = forget.add(self.data), forget.add(self.data)
        self.assertNotEqual(first, second)
        self.assertRegex(first.name, r"^\d{8}T\d{6}Z$")


if __name__ == "__main__":
    unittest.main()
