import gzip
import importlib.util
import json
import sqlite3
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

SCRIPT = Path(__file__).resolve().parents[2] / "inner/skills/home/forget-person/scripts/forget.py"
SPEC = importlib.util.spec_from_file_location("forget", SCRIPT)
forget = importlib.util.module_from_spec(SPEC)
SPEC.loader.exec_module(forget)

QUILLON, BRISA = "20260814T193207Z", "20260901T080000Z"
PEOPLE = {
    QUILLON: {"names": ["Quillon Testmann", "Quillon"], "contacts": ["@quillon:example.org", "4910000001"]},
    BRISA: {"names": ["Brisa"], "contacts": ["@brisa:example.org"]},
}
TABLES = """
CREATE TABLE sessions (id TEXT PRIMARY KEY, chat_type TEXT, user_id TEXT, chat_id INTEGER, session_key TEXT,
    display_name TEXT, origin_json TEXT);
CREATE TABLE messages (id INTEGER PRIMARY KEY, session_id TEXT, content TEXT);
CREATE VIRTUAL TABLE messages_fts USING fts5(content, content='messages', content_rowid='id');
CREATE TRIGGER put AFTER INSERT ON messages BEGIN
    INSERT INTO messages_fts(rowid, content) VALUES (new.id, new.content); END;
CREATE TRIGGER cut AFTER DELETE ON messages BEGIN
    INSERT INTO messages_fts(messages_fts, rowid, content) VALUES ('delete', old.id, old.content); END;
CREATE TABLE routes (key TEXT PRIMARY KEY, note TEXT);
"""


class ForgetTest(unittest.TestCase):
    def setUp(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.data = Path(folder.name)
        for consent, record in PEOPLE.items():
            self.write(f"people/{consent}/person.json", json.dumps(record))
            self.write(f"people/{consent}/voice.txt", "features")

    def write(self, name, text):
        path = self.data / name
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(text, encoding="utf-8")
        return path

    def run_script(self, *args, stdin=""):
        command = [sys.executable, "-I", str(SCRIPT), "--data", str(self.data), *args]
        return subprocess.run(command, input=stdin, capture_output=True, text=True, check=False)

    def database(self):
        db = sqlite3.connect(self.data / "state.db")
        self.addCleanup(db.close)
        db.executescript(TABLES)
        db.executemany(
            "INSERT INTO sessions VALUES (?,?,?,?,?,?,?)",
            [
                ("own", "dm", "@quillon:example.org", 1, "dm:@quillon:example.org", "Quillon", None),
                ("number", "dm", None, 4910000001, "dm:x", None, None),
                ("other", "dm", "@brisa:example.org", 2, "dm:@brisa:example.org", "Brisa", None),
                ("group", "group", None, 3, "g", None, '{"last": "Quillon", "count": 3}'),
            ],
        )
        said = [
            ("own", "good morning"),
            ("number", "hello"),
            ("other", "bins"),
            ("group", "Quillon has a key"),
            ("group", "dinner"),
        ]
        db.executemany("INSERT INTO messages(session_id, content) VALUES (?,?)", said)
        db.executemany("INSERT INTO routes VALUES (?,?)", [("@quillon:example.org", "a"), ("Quillon", "b"), ("x", "c")])
        db.commit()
        return db

    def test_the_person_goes_and_the_others_stay(self):
        memory = self.write(
            "memories/USER.md", "Quillon likes tea\nnever on Mondays\n§\nBrisa has plants\n§\nBins on Friday"
        )
        directory = self.write(
            "channels.json", json.dumps([{"id": "@quillon:example.org"}, {"id": "@brisa:example.org"}])
        )
        self.assertEqual(self.run_script("withdraw", QUILLON).returncode, 0)
        self.assertFalse((self.data / "people" / QUILLON).exists())
        self.assertTrue((self.data / "people" / BRISA / "voice.txt").exists())
        self.assertEqual(memory.read_text(encoding="utf-8"), "Brisa has plants\n§\nBins on Friday")
        self.assertEqual(json.loads(directory.read_text(encoding="utf-8"))[1], {"id": "@brisa:example.org"})
        self.assertNotIn("quillon", directory.read_text(encoding="utf-8").lower())

    def test_only_two_dates_stay_in_the_list(self):
        self.run_script("withdraw", QUILLON)
        text = (self.data / "people/withdrawn.csv").read_text(encoding="utf-8")
        self.assertRegex(text, rf"^{QUILLON},\d{{4}}-\d{{2}}-\d{{2}}\n$")

    def test_chats_with_the_person_go_whole_and_group_chats_lose_what_names_them(self):
        db = self.database()
        forget.withdraw(self.data, QUILLON)
        self.assertEqual([row[0] for row in db.execute("SELECT content FROM messages ORDER BY id")], ["bins", "dinner"])
        self.assertEqual(
            db.execute("SELECT count(*) FROM messages_fts WHERE messages_fts MATCH 'quillon OR morning'").fetchone(),
            (0,),
        )
        self.assertEqual(
            db.execute("SELECT user_id FROM sessions WHERE id = 'other'").fetchone(), ("@brisa:example.org",)
        )
        self.assertEqual(
            json.loads(db.execute("SELECT origin_json FROM sessions WHERE id = 'group'").fetchone()[0])["count"], 3
        )
        self.assertEqual(db.execute("PRAGMA integrity_check").fetchone(), ("ok",))
        raw = b"".join(path.read_bytes() for path in self.data.glob("state.db*")).lower()
        self.assertNotIn(b"quillon", raw)
        self.assertNotIn(b"4910000001", raw)

    def test_an_old_copy_loses_everybody_on_the_list_and_keeps_the_list(self):
        done = self.run_script("apply", "-", stdin=f"{QUILLON},2026-10-01\n20250101T000000Z,2025-02-01\n")
        self.assertEqual((done.returncode, done.stdout.split()[-1]), (0, "1"))
        self.assertFalse((self.data / "people" / QUILLON).exists())
        self.assertEqual(len((self.data / "people/withdrawn.csv").read_text(encoding="utf-8").splitlines()), 2)

    def test_a_list_the_copy_itself_brings_counts_too(self):
        self.write("people/withdrawn.csv", f"{BRISA},2026-11-01\n")
        self.run_script("apply", "-", stdin=f"{QUILLON},2026-10-01\n")
        self.assertEqual([path.name for path in (self.data / "people").iterdir()], ["withdrawn.csv"])

    def test_somebody_with_the_same_first_name_keeps_everything(self):
        other = self.write(
            f"people/{BRISA}/person.json", json.dumps({"names": ["quillon", "Quillon Other"], "contacts": []})
        )
        record = other.read_text(encoding="utf-8")
        kept = "Quillon Other likes tea\n§\nQuillon is allergic"
        notes = self.write("memories/MEMORY.md", f"{kept}\n§\nQuillon Testmann left")
        self.assertTrue(forget.withdraw(self.data, QUILLON))
        self.assertEqual(other.read_text(encoding="utf-8"), record)
        self.assertEqual(notes.read_text(encoding="utf-8"), kept)

    def test_an_old_copy_with_a_broken_record_or_list_is_cleaned_all_the_same(self):
        self.write(f"people/{QUILLON}/person.json", '{"names": ["Quillon",], "contacts": ["@quillon:example.org"')
        self.write("people/withdrawn.csv", f"Quillon left\n{BRISA},2026-11-01\n")
        notes = self.write("memories/MEMORY.md", "Quillon likes tea\n§\nbins on Monday")
        self.assertEqual(self.run_script("apply", "-", stdin=f"{QUILLON},2026-10-01\n").returncode, 0)
        self.assertEqual(notes.read_text(encoding="utf-8"), "bins on Monday")
        kept = (self.data / "people/withdrawn.csv").read_text(encoding="utf-8")
        self.assertEqual(kept.split(), [f"{QUILLON},2026-10-01", f"{BRISA},2026-11-01"])

    def test_programs_and_settings_survive_a_name_that_is_a_common_word(self):
        self.write(
            f"people/{QUILLON}/person.json",
            json.dumps({"names": ["Mark", "Mark Test"], "contacts": ["@mark:example.org"]}),
        )
        skill = self.write("skills/tidy/SKILL.md", "Mark every box.\nAsk Mark Test first.\n")
        settings = self.write("config.yaml", 'mark: true\nallowed:\n  - "@mark:example.org"\nowner: Mark Test\n')
        forget.withdraw(self.data, QUILLON)
        self.assertEqual(skill.read_text(encoding="utf-8"), "Mark every box.\n")
        self.assertEqual(settings.read_text(encoding="utf-8").splitlines()[::3], ["mark: true", "owner: deleted"])
        self.assertNotIn("@mark", settings.read_text(encoding="utf-8"))

    def test_packed_logs_that_name_the_person_go(self):
        for name, text in (("one", "Quillon wrote"), ("two", "nobody wrote")):
            path = self.data / "logs" / f"{name}.log.2.gz"
            path.parent.mkdir(exist_ok=True)
            path.write_bytes(gzip.compress(text.encode()))
        forget.withdraw(self.data, QUILLON)
        self.assertEqual([path.name for path in (self.data / "logs").iterdir()], ["two.log.2.gz"])

    def test_a_link_out_of_the_data_is_never_followed(self):
        with tempfile.TemporaryDirectory() as outside:
            target = Path(outside, "note.txt")
            target.write_text("Quillon\n", encoding="utf-8")
            (self.data / "link.txt").symlink_to(target)
            (self.data / "folder").symlink_to(outside)
            forget.withdraw(self.data, QUILLON)
            self.assertEqual(target.read_text(encoding="utf-8"), "Quillon\n")

    def test_wrong_input_changes_nothing_and_fails(self):
        before = sorted(self.data.rglob("*"))
        for args, stdin in (
            (("withdraw", "20200101T000000Z"), ""),
            (("withdraw", "../../etc"), ""),
            (("apply", "-"), f"{QUILLON},2026-10-01,Quillon\n"),
        ):
            with self.subTest(args):
                self.assertNotEqual(self.run_script(*args, stdin=stdin).returncode, 0)
                self.assertEqual(sorted(self.data.rglob("*")), before)

    def test_a_wrong_record_stops_before_anything_is_deleted(self):
        notes = self.write("memories/MEMORY.md", "a cat\n§\nQuillon is here")
        records = (
            "{broken",
            '{"names": "Quillon", "contacts": []}',
            '{"name": ["Quillon"], "contacts": []}',
            '{"names": ["Quillon"], "contacts": [4910000001]}',
        )
        for record in records:
            with self.subTest(record):
                self.write(f"people/{QUILLON}/person.json", record)
                self.assertNotEqual(self.run_script("withdraw", QUILLON).returncode, 0)
                self.assertTrue((self.data / "people" / QUILLON / "voice.txt").exists())
                self.assertFalse((self.data / "people/withdrawn.csv").exists())
                self.assertEqual(notes.read_text(encoding="utf-8"), "a cat\n§\nQuillon is here")

    def test_somebody_who_gave_no_name_can_go_too(self):
        self.write(f"people/{QUILLON}/person.json", '{"names": [], "contacts": []}')
        self.assertTrue(forget.withdraw(self.data, QUILLON))
        self.assertFalse((self.data / "people" / QUILLON).exists())
        self.assertEqual(forget.withdraw(self.data, BRISA), "")

    def test_a_folder_without_a_record_still_goes_from_an_old_copy(self):
        (self.data / "people" / QUILLON / "person.json").unlink()
        self.assertEqual(self.run_script("apply", "-", stdin=f"{QUILLON},2026-10-01\n").returncode, 0)
        self.assertFalse((self.data / "people" / QUILLON).exists())

    def test_a_file_that_cannot_be_searched_is_named_and_the_next_try_ends_the_work(self):
        broken = self.write("cache.db", "")
        broken.write_bytes(b"SQLite format 3\x00" + b"junk" * 300)
        notes = self.write("notes/plan.md", "tea for Quillon\nbins\n")
        done = self.run_script("withdraw", QUILLON)
        self.assertNotEqual(done.returncode, 0)
        self.assertIn("cache.db", done.stderr)
        self.assertEqual(notes.read_text(encoding="utf-8"), "bins\n")
        self.assertTrue((self.data / "people" / QUILLON).exists())
        broken.unlink()
        self.assertEqual(self.run_script("withdraw", QUILLON).returncode, 0)
        self.assertFalse((self.data / "people" / QUILLON).exists())

    def test_file_names_word_endings_and_packed_values_count_too(self):
        for name in ("notes/quillon_testmann.md", "notes/Quillon Testmann.txt"):
            self.write(name, "likes tea")
        letter = self.write("notes/list.md", "Quillons Geburtstag\nQuillon's key\nbins\n")
        db = sqlite3.connect(self.data / "vectors.db")
        self.addCleanup(db.close)
        db.execute("CREATE TABLE facts (id INTEGER PRIMARY KEY, body BLOB)")
        db.execute("CREATE TABLE calls (number INTEGER PRIMARY KEY)")
        db.executemany("INSERT INTO facts(body) VALUES (?)", [(b"\xff\x00Quillon\x00",), (b"\xff\x00bins",)])
        db.executemany("INSERT INTO calls VALUES (?)", [(4910000001,), (4910000002,)])
        db.commit()
        self.assertEqual(self.run_script("withdraw", QUILLON).returncode, 0)
        self.assertEqual([path.name for path in (self.data / "notes").iterdir()], ["list.md"])
        self.assertEqual(letter.read_text(encoding="utf-8"), "bins\n")
        self.assertEqual([row[0] for row in db.execute("SELECT body FROM facts")], [b"", b"\xff\x00bins"])
        self.assertEqual(db.execute("SELECT number FROM calls").fetchall(), [(4910000002,)])

    def test_a_name_that_only_looks_like_another_one_stays(self):
        jen, jens = "20260701T080000Z", "20260702T080000Z"
        self.write(f"people/{jen}/person.json", '{"names": ["Jen", "Jo"], "contacts": []}')
        self.write(f"people/{jens}/person.json", '{"names": ["Jens Probe"], "contacts": []}')
        notes = self.write("notes/list.md", "Jens hates onions\nJen hates tea\nbins\n")
        self.write("notes/jens.md", "likes chess")
        db = sqlite3.connect(self.data / "vectors.db")
        self.addCleanup(db.close)
        db.execute("CREATE TABLE facts (body BLOB)")
        packed = [(b"\xff\x00jo\x00",), (b"Jo likes chess",)]
        db.executemany("INSERT INTO facts VALUES (?)", packed)
        db.commit()
        self.assertEqual(forget.withdraw(self.data, jen), "")
        self.assertEqual(notes.read_text(encoding="utf-8"), "Jens hates onions\nbins\n")
        self.assertTrue((self.data / "notes/jens.md").exists())
        self.assertEqual([row[0] for row in db.execute("SELECT body FROM facts")], [packed[0][0], b""])

    def test_a_folder_named_after_the_person_goes(self):
        self.write("notes/Quillon Testmann/about/games.md", "likes chess")
        self.write("notes/bins/list.md", "on Monday")
        self.assertEqual(forget.withdraw(self.data, QUILLON), "")
        self.assertEqual([path.name for path in (self.data / "notes").iterdir()], ["bins"])

    def test_a_wrong_record_in_an_old_copy_takes_only_what_the_person_is_called(self):
        record = {"names": "Quillon", "language": "de", "role": "guest", "name": "voice"}
        self.write(f"people/{QUILLON}/person.json", json.dumps(record))
        settings = self.write("config.yaml", "name: walle\nlanguage: de\n")
        notes = self.write("memories/MEMORY.md", "a guest likes tea\n§\nQuillon is here")
        forget.apply(self.data, f"{QUILLON},2026-10-01\n")
        self.assertEqual(settings.read_text(encoding="utf-8"), "name: walle\nlanguage: de\n")
        self.assertEqual(notes.read_text(encoding="utf-8"), "a guest likes tea")
        self.assertFalse((self.data / "people" / QUILLON).exists())

    def test_a_contact_two_people_share_deletes_nothing_of_the_other(self):
        self.write(f"people/{BRISA}/person.json", json.dumps({"names": ["Brisa"], "contacts": ["4910000001"]}))
        notes = self.write("notes/phone.md", "4910000001 is the phone of Brisa\n")
        self.assertTrue(forget.withdraw(self.data, QUILLON))
        self.assertEqual(notes.read_text(encoding="utf-8"), "4910000001 is the phone of Brisa\n")

    def test_two_people_never_share_a_time_of_consent(self):
        first, second = forget.add(self.data), forget.add(self.data)
        self.assertNotEqual(first, second)
        self.assertRegex(first.name, r"^\d{8}T\d{6}Z$")
