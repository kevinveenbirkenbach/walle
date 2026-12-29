import shutil
import unittest

from tests.skills.protected.repository import _servers as invented
from tests.skills.protected.repository._bench import TwoServers

SECRET = "token: hunter2\n"


class PrivateFilesTest(TwoServers):
    def setUp(self):
        super().setUp()
        self.private = self.root / "settings"
        self.private.mkdir()
        invented.git(self.private, "init", "--quiet", "--bare", "--initial-branch=main")
        invented.commit(self.private, SECRET)
        invented.commit(self.private, "newer\n")

    def search(self, *more):
        return self.run_check("--private", str(self.private), *more)

    def leaks(self):
        return [line.split(": ")[0].split()[1] for line in self.search()[1].splitlines() if "private settings" in line]

    def test_private_files_that_lie_nowhere_else_are_no_news(self):
        self.assertEqual((self.search()[0], self.leaks()), (0, []))
        self.assertEqual(self.search("--news"), (0, ""))

    def test_a_private_file_on_github_is_red_also_when_it_was_deleted_there(self):
        invented.commit_on(self.lamp, SECRET, "idea", "main")
        self.mirror()
        for text in ("later\n", "still later\n"):
            self.assertEqual(self.leaks(), ["robot/lamp"])
            status, shown = self.search()
            self.assertEqual(status, 1)
            self.assertNotIn("hunter2", shown)
            invented.commit_on(self.lamp, text, "idea", "idea")
            self.mirror()

    def test_forks_and_exceptions_and_the_original_are_searched_too(self):
        for name in ("robot/fork", "robot/huge", "owner/house"):
            folder = self.away.root / f"{name}.git"
            folder = folder if folder.exists() else invented.make(self.away, name)
            invented.commit(folder, SECRET)
        self.away.forks = {"fork"}
        self.settings('huge = "lies elsewhere"')
        self.assertEqual(self.leaks(), ["owner/house", "robot/fork", "robot/huge"])

    def test_a_file_that_only_a_closed_pull_request_holds_is_found(self):
        invented.commit_on(self.lamp, SECRET, "idea", "main")
        invented.git(self.lamp, "update-ref", "refs/pull/7/head", "refs/heads/idea")
        invented.git(self.lamp, "update-ref", "-d", "refs/heads/idea")
        self.assertEqual(self.leaks(), ["robot/lamp"])

    def test_of_a_fork_only_today_counts(self):
        fork = invented.make(self.away, "robot/fork")
        self.away.forks = {"fork"}
        invented.commit(fork, SECRET)
        invented.commit(fork, "later\n")
        self.assertEqual(self.leaks(), [])

    def test_a_file_that_looks_the_same_everywhere_is_no_leak(self):
        invented.commit(self.lamp, "do what you want\n")
        invented.git(self.lamp, "update-ref", "refs/heads/more", invented.nested(self.lamp, "LICENSE", "do what you want\n"))
        copy = self.root / "licensed"
        invented.git(self.root, "init", "--quiet", str(copy))
        for name in ("LICENSE", "below/LICENSE"):
            (copy / name).parent.mkdir(exist_ok=True)
            (copy / name).write_text("do what you want\n", encoding="utf-8")
        invented.git(copy, "add", "--all")
        invented.git(copy, "commit", "--quiet", "--message=x")
        self.private = copy
        self.assertEqual((self.search()[0], self.leaks()), (0, []))

    def test_no_content_is_loaded_for_the_search(self):
        invented.commit(self.lamp, SECRET)
        self.search()
        self.assertEqual([given for given in self.away.wanted if b"filter blob:none" not in given], [])
        self.assertTrue(self.away.wanted)

    def test_an_empty_file_is_everywhere_and_no_leak(self):
        invented.commit(self.private, "")
        invented.commit(self.lamp, "")
        self.assertEqual(self.leaks(), [])

    def test_a_search_that_does_not_work_is_unknown_and_red_after_a_day(self):
        self.away.closed = True
        self.assertIn("unknown  robot/lamp (private files)", self.search()[1])
        self.later(24)
        self.assertIn("red      robot/lamp (private files)", self.search()[1])

    def test_a_folder_that_cannot_be_searched_is_refused(self):
        shutil.rmtree(self.private)
        self.assertEqual(self.search()[0], 1)
        self.private.mkdir()
        invented.git(self.private, "init", "--quiet", "--bare")
        self.assertEqual(self.search()[0], 1)

    def test_a_folder_that_lost_a_part_is_refused_and_not_half_searched(self):
        tree = invented.git(self.private, "rev-parse", "main~1^{tree}").decode().strip()
        (self.private / "objects" / tree[:2] / tree[2:]).unlink()
        self.assertEqual(self.search()[0], 1)

    def test_a_folder_that_holds_only_the_end_of_its_history_is_refused(self):
        short = self.root / "short"
        invented.git(self.root, "clone", "--quiet", "--bare", "--depth=1", self.private.as_uri(), str(short))
        self.private = short
        self.assertEqual(self.search()[0], 1)


if __name__ == "__main__":
    unittest.main()
