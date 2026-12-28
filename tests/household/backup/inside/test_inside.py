import contextlib
import io
import json
import shutil
import sqlite3
import tempfile
import unittest.mock
from functools import partial
from pathlib import Path

from scripts.household.backup.pi.in_box import inside
from tests.household.backup.inside import _sync_list

HERE = Path(__file__).parent
QUESTION = Path(inside.__file__).with_name("messages.sql").read_text(encoding="utf-8")
CHATS = partial(inside.chats, question=QUESTION)


def filled(path, script):
    with contextlib.closing(sqlite3.connect(path)) as db:
        db.executescript((HERE / script).read_text(encoding="utf-8"))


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
        filled(self.data / "state.db", "chats.sql")

    def counts(self):
        checks = (CHATS, inside.memory, inside.skills, inside.settings)
        return [check(str(self.data))[1] for check in checks]

    def test_everything_of_a_whole_copy_is_counted(self):
        self.assertEqual(self.counts(), [3, 2, 1, 2])

    def test_the_answer_for_the_pi_counts_the_chats_with_the_question_it_is_given(self):
        said = io.StringIO()
        with unittest.mock.patch.object(inside, "postgres", return_value=("none", 0)), contextlib.redirect_stdout(said):
            inside.main(str(self.data), "database", QUESTION)
        self.assertEqual([count for name, _, _, count in json.loads(said.getvalue()) if name == "Chats"], [3])

    def test_a_link_that_leads_nowhere_spoils_no_copy(self):
        (self.data / "skills/odd").mkdir()
        for name in ("memories/KEY.md", "skills/odd/SKILL.md", "other.db"):
            (self.data / name).symlink_to("/no/such/place")
        self.assertEqual(self.counts(), [3, 2, 1, 2])

    def test_each_missing_or_damaged_part_fails_its_own_check(self):
        for name, check in (("state.db", CHATS), ("config.yaml", inside.settings)):
            with self.subTest(name):
                (self.data / name).write_bytes(b"")
                self.assertRaises(inside.Wrong, check, str(self.data))
        for name, check in (("memories", inside.memory), ("skills", inside.skills)):
            with self.subTest(name):
                shutil.rmtree(self.data / name)
                self.assertRaises(inside.Wrong, check, str(self.data))

    def test_a_damaged_page_of_any_database_is_found(self):
        broken = self.data / "extra.db"
        filled(broken, "pages.sql")
        content = bytearray(broken.read_bytes())
        content[8192:12288] = b"\xff" * 4096
        broken.write_bytes(content)
        with self.assertRaises(inside.Wrong):
            CHATS(str(self.data))

    def test_an_index_with_a_function_of_another_program_hides_no_damaged_page(self):
        path = self.data / ".sync_6d4bee4d9df5.db"
        _sync_list.fill(path)
        said = "2 files intact (1 without a look at the indexes), 3 chat messages"
        self.assertEqual(CHATS(str(self.data)), (said, 3))
        content = bytearray(path.read_bytes())
        content[12288:16384] = b"\xff" * 4096
        path.write_bytes(content)
        with self.assertRaises(inside.Wrong):
            CHATS(str(self.data))


if __name__ == "__main__":
    unittest.main()
