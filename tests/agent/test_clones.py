import os
import unittest

from tests.agent.bench import BenchCase

ANSWERS = 'shift 3\n"$@"\n'


class CloneCase(BenchCase):
    def setUp(self):
        super().setUp()
        self.work = self.clone(self.tmp / "work")

    def kept(self, reason):
        result = self.assert_kept(self.work)
        self.assertIn(reason, result.line("work"), result.out)
        self.assertEqual(0, result.code, result.out + result.err)


class TestOpenWork(CloneCase):

    def test_a_clean_and_pushed_clone_goes(self):
        result = self.run_program("--apply")
        self.assertFalse(self.work.exists(), result.out)

    def test_changes_stay(self):
        changes = {
            "changed": lambda: self.write(self.work / "code.txt", "better"),
            "new": lambda: self.work_in(self.work / "new.txt"),
            "staged": lambda: self.git(self.work, "add", str(self.work_in(self.work / "staged.txt"))),
            "removed": lambda: (self.work / "code.txt").unlink(),
        }
        for name, change in changes.items():
            with self.subTest(name):
                self.setUp()
                change()
                self.kept("dirty=1 ")

    def test_unpushed_commits_stay(self):
        self.commit(self.work, "second")
        self.kept("unpushed=1 ")

    def test_a_stash_stays(self):
        self.write(self.work / "code.txt", "better")
        self.git(self.work, "stash", "-q")
        self.kept("stash=1 ")

    def test_a_clone_without_a_remote_stays(self):
        self.git(self.work, "remote", "remove", "origin")
        self.kept("remotes=0")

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

    def branch_on(self, remote):
        self.git(self.work, "checkout", "-q", "-b", "feature")
        self.commit(self.work, "only on that remote")
        self.git(self.work, "push", "-q", "-u", remote, "feature")

    def test_a_branch_whose_remote_was_taken_out_of_the_settings_stays(self):
        other = self.root / "remotes" / "other.git"
        self.git(self.root, "init", "-q", "--bare", str(other))
        self.git(self.work, "remote", "add", "other", str(other))
        self.branch_on("other")
        self.git(self.work, "config", "--remove-section", "remote.other")
        self.kept("unpushed=1 ")

    def test_a_clone_whose_remote_folder_is_gone_stays(self):
        (self.root / "remotes" / "0.git").rename(self.root / "elsewhere")
        self.kept("remotes=-1")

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

    def test_files_that_git_ignores_stay(self):
        self.work_in(self.work / "notes.db")
        self.kept("dirty=1 ")

    def test_ignored_folders_that_every_build_makes_again_do_not_count(self):
        self.work_in(self.work / "node_modules" / "pack" / "index.js")
        self.work_in(self.work / "__pycache__" / "code.pyc")
        self.run_program("--apply")
        self.assertFalse(self.work.exists())

    def test_changes_that_a_setting_hides_stay(self):
        self.git(self.work, "config", "status.showUntrackedFiles", "no")
        self.work_in(self.work / "new.txt")
        self.kept("dirty=1 ")

    def test_changes_that_a_mark_in_the_index_hides_stay(self):
        for mark in ("--skip-worktree", "--assume-unchanged"):
            with self.subTest(mark):
                self.setUp()
                self.git(self.work, "update-index", mark, "code.txt")
                self.write(self.work / "code.txt", "my own")
                self.kept("dirty=1 ")

    def test_patches_that_are_not_applied_yet_stay(self):
        self.write(self.work / ".git" / "rebase-apply" / "0002", "patch")
        self.kept("unfinished: rebase-apply")

    def test_files_beside_a_clone_that_works_elsewhere_stay(self):
        self.git(self.work, "config", "core.worktree", str(self.clone(self.root / "elsewhere")))
        self.work_in(self.work / "new.txt")
        self.kept("git works in another folder")


class TestWhatGitRefuses(CloneCase):
    def test_a_clone_of_another_owner_stays(self):
        self.replace("runuser", f"export GIT_TEST_ASSUME_DIFFERENT_OWNER=1\n{ANSWERS}")
        self.kept("dubious ownership")

    def test_a_broken_index_stays(self):
        self.write(self.work / ".git" / "index", "broken")
        self.kept("dirty=-1 ")

    def test_a_broken_branch_stays(self):
        self.write(self.work / ".git" / "refs" / "heads" / "feature", "broken")
        self.kept("unpushed=-1 ")

    def test_an_answer_with_a_warning_is_no_answer(self):
        self.replace("runuser", f"echo 'warning: could not open directory' >&2\n{ANSWERS}")
        self.kept("could not open directory")

    def test_an_empty_git_folder_inside_a_clean_clone_stays(self):
        inner = self.work / "node_modules" / "inner"
        self.work_in(inner / "notes.txt")
        (inner / ".git").mkdir()
        self.kept("git works in another folder")

    def test_a_broken_bare_clone_inside_a_clean_clone_stays(self):
        inner = self.work / "node_modules" / "inner.git"
        for name in ("objects/pack/data", "refs/heads/feature"):
            self.work_in(inner / name)
        self.kept("git works in another folder")

    def test_nothing_goes_without_git(self):
        (self.root / "bin" / "runuser").unlink()
        self.path = str(self.root / "bin")
        for name in ("find", "gzip", "tar", "bash", "env", "cat", "basename"):
            self.replace(name, f'exec {self.real(name)} "$@"')
        self.kept("runuser is missing")


class TestWhereClonesHide(BenchCase):
    def dirty_clone(self, *folders):
        self.work_in(self.clone(self.tmp.joinpath("entry", *folders)) / "new.txt")
        return self.tmp / "entry"

    def test_a_clone_deep_inside_is_found(self):
        self.assert_kept(self.dirty_clone("1", "2", "3", "4", "5", "6", "7"))

    def test_a_clean_clone_deep_inside_goes_with_its_folder(self):
        self.clone(self.tmp / "entry" / "1" / "2" / "3" / "4" / "5" / "6")
        self.run_program("--apply")
        self.assertEqual([], os.listdir(self.tmp))

    def test_a_clone_in_a_folder_the_search_skipped_is_found(self):
        for name in ("node_modules", ".venv", "__pycache__", ".git"):
            with self.subTest(name):
                self.setUp()
                self.assert_kept(self.dirty_clone(name, "src", "pack"))

    def test_a_bare_clone_stays(self):
        bare = self.tmp / "bare"
        self.git(self.root, "clone", "-q", "--bare", str(self.clone(self.root / "source")), str(bare))
        self.assert_kept(bare)

    def test_a_linked_worktree_with_work_stays(self):
        home = self.clone(self.root / "home-clone")
        tree = self.tmp / "tree"
        for name, change in (
            ("changed", lambda: self.work_in(tree / "new.txt")),
            ("on no branch", lambda: self.commit(tree, "on no branch")),
        ):
            with self.subTest(name):
                self.git(home, "worktree", "add", "-q", "--detach", str(tree))
                change()
                self.assert_kept(tree)
                self.git(home, "worktree", "remove", "--force", str(tree))

    def test_a_clean_linked_worktree_goes_and_its_clone_stays(self):
        home = self.clone(self.root / "home-clone")
        self.git(home, "worktree", "add", "-q", "--detach", str(self.tmp / "tree"))
        self.assert_kept(home / "code.txt")
        self.assertEqual([], os.listdir(self.tmp))

    def test_a_clone_that_a_worktree_elsewhere_needs_stays(self):
        clone = self.clone(self.tmp / "needed")
        tree = self.root / "tree"
        self.git(clone, "worktree", "add", "-q", "--detach", str(tree))
        self.git(tree, "add", str(self.work_in(tree / "staged.txt")))
        result = self.assert_kept(clone)
        self.assertIn("a worktree in another place needs it", result.line("needed"))
        self.assertIn("staged.txt", self.git(tree, "status", "--porcelain"))

    def parent_with_module(self):
        module = self.clone(self.root / "module")
        parent = self.clone(self.tmp / "parent")
        url = self.git(module, "remote", "get-url", "origin")
        self.git(parent, "submodule", "add", "-q", url, "module")
        self.commit(parent, "with a submodule")
        self.git(parent, "push", "-q")
        return parent

    def test_a_clean_submodule_goes_with_its_clone(self):
        self.parent_with_module()
        result = self.run_program("--apply")
        self.assertEqual([], os.listdir(self.tmp), result.out)

    def test_a_submodule_with_its_own_commits_stays(self):
        parent = self.parent_with_module()
        self.git(parent, "config", "submodule.module.ignore", "all")
        self.commit(parent / "module", "only here")
        self.assert_kept(parent)

    def test_commits_of_a_submodule_that_was_taken_out_stay(self):
        parent = self.parent_with_module()
        self.commit(parent / "module", "only here")
        self.git(parent / "module", "checkout", "-q", "HEAD~1")
        self.git(parent, "submodule", "--quiet", "deinit", "module")
        self.assertEqual("", self.git(parent, "status", "--porcelain"))
        self.assert_kept(parent)


if __name__ == "__main__":
    unittest.main()
