import shutil
import unittest
from pathlib import Path

from tests.agent._bench import CloneCase, listing


class TestCommits(CloneCase):
    def test_unpushed_commits_stay(self):
        self.commit(self.work, "second")
        self.kept("unpushed=1 ")

    def test_commits_on_no_branch_stay(self):
        self.git(self.work, "checkout", "-q", "--detach")
        self.commit(self.work, "on no branch")
        self.kept("unpushed=1 ")

    def test_commits_left_behind_on_no_branch_stay(self):
        self.git(self.work, "checkout", "-q", "--detach")
        self.commit(self.work, "left behind")
        self.git(self.work, "checkout", "-q", "main")
        self.kept("unpushed=1 ")

    def test_commits_only_under_a_tag_stay(self):
        self.git(self.work, "checkout", "-q", "--detach")
        self.commit(self.work, "tagged")
        self.git(self.work, "tag", "try")
        self.git(self.work, "checkout", "-q", "main")
        self.git(self.work, "reflog", "expire", "--expire=now", "--all")
        self.kept("unpushed=1 ")

    def test_a_branch_whose_remote_was_taken_out_of_the_settings_stays(self):
        other = self.root / "remotes" / "other.git"
        self.git(self.root, "init", "-q", "--bare", str(other))
        self.git(self.work, "remote", "add", "other", str(other))
        self.branch_on("other")
        self.git(self.work, "config", "--remove-section", "remote.other")
        self.kept("unpushed=1 ")

    def test_a_clone_whose_remote_folder_is_gone_stays(self):
        (self.root / "remotes" / "0.git").rename(self.root / "elsewhere")
        self.kept("remotes=0")

    def test_clones_that_are_only_pushed_to_each_other_stay(self):
        other = self.tmp / "pair" / "other"
        self.git(self.root, "clone", "-q", str(self.work), str(other))
        self.work.rename(self.tmp / "pair" / "work")
        self.git(other, "remote", "set-url", "origin", "../work")
        self.git(self.tmp / "pair" / "work", "remote", "set-url", "origin", f"file://{other}")
        result = self.assert_kept(self.tmp / "pair")
        self.assertIn("remotes=0", result.line("pair"))

    def test_a_branch_that_was_deleted_on_the_remote_stays(self):
        self.branch_on("origin")
        self.git(self.root / "remotes" / "0.git", "branch", "-q", "-D", "feature")
        self.git(self.work, "fetch", "-q", "--prune")
        self.kept("unpushed=1 ")


class TestWhatTheRemoteHas(CloneCase):
    def hub(self):
        return self.root / "remotes" / "0.git"

    def goes(self):
        result = self.run_program("--apply")
        self.assertFalse(self.work.exists(), result.out)

    def someone_else_pushes(self):
        other = self.root / "other"
        self.git(self.root, "clone", "-q", str(self.hub()), str(other))
        self.commit(other, "by someone else")
        self.git(other, "push", "-q")

    def test_a_clone_goes_when_its_branch_moved_on(self):
        self.someone_else_pushes()
        self.goes()

    def test_commits_that_only_look_pushed_stay(self):
        for moved_on in (False, True):
            with self.subTest(moved_on):
                self.fresh_bench()
                if moved_on:
                    self.someone_else_pushes()
                self.commit(self.work, "never pushed")
                self.git(self.work, "update-ref", "refs/remotes/origin/main", "HEAD")
                self.kept("unpushed=1 ")

    def test_a_clone_from_a_bundle_stays_until_its_commits_are_pushed(self):
        self.commit(self.work, "only in the bundle")
        bundle = self.root / "work.bundle"
        self.git(self.work, "bundle", "create", "-q", str(bundle), "--all")
        shutil.rmtree(self.work)
        self.git(self.root, "clone", "-q", "-b", "main", str(bundle), str(self.work))
        self.kept("remotes=0")
        self.git(self.work, "remote", "set-url", "origin", str(self.hub()))
        self.kept("unpushed=1 ")
        self.git(self.work, "push", "-q")
        self.goes()

    def test_a_branch_that_is_gone_on_the_remote_since_the_last_fetch_stays(self):
        self.branch_on("origin")
        self.git(self.hub(), "branch", "-q", "-D", "feature")
        self.kept("unpushed=1 ")

    def test_a_remote_that_is_another_repository_by_now_stays(self):
        self.commit(self.work, "pushed to the first one")
        self.git(self.work, "push", "-q")
        shutil.rmtree(self.hub())
        self.clone(self.root / "another")
        self.commit(self.root / "another", "not the same")
        self.git(self.root / "another", "push", "-q")
        self.kept("unpushed=")

    def test_a_remote_that_does_not_answer_keeps_the_clone(self):
        self.git(self.work, "remote", "set-url", "origin", "http://user:hidden@127.0.0.1:9/work.git")
        self.kept("127.0.0.1")
        self.assertNotIn("hidden", self.run_program("--apply").out)

    def test_a_remote_that_reads_from_the_clone_does_not_count(self):
        backup = self.root / "remotes" / "backup.git"
        self.git(self.root, "clone", "-q", "--bare", "--shared", str(self.work), str(backup))
        self.git(self.work, "remote", "set-url", "origin", str(backup))
        self.kept("remotes=0")

    def test_a_tag_with_a_text_of_its_own_stays_until_it_is_pushed(self):
        self.git(self.work, "tag", "-a", "v1", "-m", "notes written by hand")
        self.kept("unpushed=1 ")
        self.git(self.work, "push", "-q", "--tags")
        self.goes()

    def test_a_clone_of_a_tag_that_is_on_no_branch_goes(self):
        self.git(self.work, "checkout", "-q", "--detach")
        self.commit(self.work, "release")
        self.git(self.work, "tag", "-a", "v1", "-m", "release")
        self.git(self.work, "push", "-q", "--tags")
        shutil.rmtree(self.work)
        self.git(self.root, "clone", "-q", "--depth", "1", "-b", "v1", f"file://{self.hub()}", str(self.work))
        self.goes()

    def test_commits_of_a_worktree_that_was_taken_out_stay(self):
        tree = self.root / "tree"
        self.git(self.work, "worktree", "add", "-q", "--detach", str(tree))
        self.commit(tree, "only there")
        self.commit(tree, "index on orders makes the report fast")
        self.git(self.work, "worktree", "remove", str(tree))
        self.kept("unpushed=2 ")

    def test_commits_that_were_only_fetched_from_a_file_stay(self):
        other = self.root / "other"
        self.git(self.root, "clone", "-q", str(self.work), str(other))
        self.commit(other, "only in the bundle")
        self.git(other, "bundle", "create", "-q", str(self.root / "more.bundle"), "main")
        self.git(self.work, "fetch", "-q", str(self.root / "more.bundle"), "main")
        self.kept("unpushed=1 ")

    def test_a_stash_that_was_taken_back_does_not_count(self):
        self.write(self.work / "code.txt", "better")
        self.git(self.work, "stash", "-q")
        self.git(self.work, "stash", "pop", "-q")
        self.commit(self.work, "better")
        self.git(self.work, "push", "-q")
        self.goes()

    def test_a_branch_that_only_a_pull_request_holds_stays(self):
        self.commit(self.work, "own work")
        self.git(self.work, "push", "-q", "origin", "HEAD:refs/pull/7/head")
        self.kept("unpushed=1 ")

    def test_a_clone_that_fetched_only_a_part_stays_and_gets_nothing_new(self):
        hub = self.git(self.work, "remote", "get-url", "origin")
        self.commit(self.work, "second")
        self.git(self.work, "push", "-q")
        self.git(Path(hub), "config", "uploadpack.allowFilter", "true")
        self.git(self.root, "clone", "-q", "--no-checkout", "--filter=tree:0", f"file://{hub}", str(self.tmp / "part"))
        before = listing(self.tmp / "part")
        self.assertIn("clone .:", self.run_program("--apply").line("part"))
        self.assertEqual(before, listing(self.tmp / "part"))

    def test_a_pull_request_that_was_only_fetched_does_not_count(self):
        self.git(self.work, "checkout", "-q", "--detach")
        self.commit(self.work, "of someone else")
        self.git(self.work, "push", "-q", "origin", "HEAD:refs/pull/7/head")
        self.goes()


if __name__ == "__main__":
    unittest.main()
