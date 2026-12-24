import shutil
import sqlite3
import tempfile
import unittest
from pathlib import Path

from scripts.household.backup.pi.in_box import inside


class InsideTest(unittest.TestCase):
    def setUp(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.data = Path(folder.name)
        for name in ("memories", "skills/home/tea"):
            (self.data / name).mkdir(parents=True)
        (self.data / "memories/MEMORY.md").write_text("tea\n§\nbins\n", encoding="utf-8")
        (self.data / "skills/home/tea/SKILL.md").write_text("tea", encoding="utf-8")
        (self.data / "config.yaml").write_text("# invented\nmodel: x\nmemory:\n  on: true\n", encoding="utf-8")
        with sqlite3.connect(self.data / "state.db") as db:
            db.execute("CREATE TABLE messages (content TEXT)")
            db.executemany("INSERT INTO messages VALUES (?)", [("hello",)] * 3)
        db.close()

    def counts(self):
        checks = (inside.chats, inside.memory, inside.skills, inside.settings)
        return [check(str(self.data))[1] for check in checks]

    def test_everything_of_a_whole_copy_is_counted(self):
        self.assertEqual(self.counts(), [3, 2, 1, 2])

    def test_a_link_that_leads_nowhere_spoils_no_copy(self):
        (self.data / "skills/odd").mkdir()
        for name in ("memories/KEY.md", "skills/odd/SKILL.md", "other.db"):
            (self.data / name).symlink_to("/no/such/place")
        self.assertEqual(self.counts(), [3, 2, 1, 2])

    def test_each_missing_or_damaged_part_fails_its_own_check(self):
        for name, check in (("state.db", inside.chats), ("config.yaml", inside.settings)):
            with self.subTest(name):
                (self.data / name).write_bytes(b"")
                self.assertRaises(inside.Wrong, check, str(self.data))
        for name, check in (("memories", inside.memory), ("skills", inside.skills)):
            with self.subTest(name):
                shutil.rmtree(self.data / name)
                self.assertRaises(inside.Wrong, check, str(self.data))

    def test_a_damaged_page_of_any_database_is_found(self):
        broken = self.data / "extra.db"
        with sqlite3.connect(broken) as db:
            db.execute("CREATE TABLE t (n TEXT)")
            db.executemany("INSERT INTO t VALUES (?)", [("x" * 900,)] * 40)
        db.close()
        content = bytearray(broken.read_bytes())
        content[8192:12288] = b"\xff" * 4096
        broken.write_bytes(content)
        with self.assertRaises(inside.Wrong):
            inside.chats(str(self.data))


if __name__ == "__main__":
    unittest.main()
