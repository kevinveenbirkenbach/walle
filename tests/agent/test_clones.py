import os
import shutil
import time
import unittest

from tests.agent.bench import BenchCase, CloneCase, listing

ANSWERS = 'shift 3\n"$@"\n'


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
                self.fresh_bench()
                change()
                self.kept("dirty=1 ")

    def test_a_stash_stays(self):
        self.write(self.work / "code.txt", "better")
        self.git(self.work, "stash", "-q")
        self.kept("stash=1 ")

    def test_a_clone_without_a_remote_stays(self):
        self.git(self.work, "remote", "remove", "origin")
        self.kept("remotes=0")

    def test_files_that_git_ignores_stay(self):
        self.work_in(self.work / "notes.db")
        self.kept("dirty=1 ")

    def test_ignored_folders_that_every_build_makes_again_do_not_count(self):
        self.work_in(self.work / "node_modules" / "pack" / "index.js")
        self.work_in(self.work / "__pycache__" / "code.pyc")
        self.work_in(self.work / ".venv" / "bin" / "python")
        self.run_program("--apply")
        self.assertFalse(self.work.exists())

    def test_ignored_folders_whose_name_only_ends_like_a_built_one_stay(self):
        self.write(self.work / ".gitignore", "*node_modules/\n")
        self.commit(self.work, "ignore more")
        self.git(self.work, "push", "-q")
        self.work_in(self.work / "my_node_modules" / "notes")
        self.kept("dirty=1 ")

    def test_changes_that_a_setting_hides_stay(self):
        changes = {
            "status.showUntrackedFiles=no": lambda: self.work_in(self.work / "new.txt"),
            "core.fileMode=false": lambda: (self.work / "code.txt").chmod(0o755),
            "core.ignoreCase=true": lambda: self.work_in(self.work / "CODE.txt"),
        }
        for setting, change in changes.items():
            with self.subTest(setting):
                self.fresh_bench()
                self.git(self.work, "config", *setting.split("="))
                change()
                self.kept("dirty=1 ")

    def test_changes_that_look_like_the_file_before_stay(self):
        file = self.age(self.work / "code.txt", 60)
        self.git(self.work, "config", "core.trustctime", "false")
        self.git(self.work, "config", "core.checkStat", "minimal")
        self.git(self.work, "update-index", "--refresh")
        time.sleep(1.1)
        date = file.stat().st_mtime_ns
        file.write_text(file.read_text(encoding="utf-8").upper(), encoding="utf-8")
        os.utime(file, ns=(date, date))
        self.kept("dirty=1 ")

    def test_changes_that_a_watcher_does_not_tell_stay(self):
        self.write(self.root / "watcher", "#!/bin/bash\nprintf 'token\\0'\n").chmod(0o755)
        self.git(self.work, "config", "core.fsmonitor", str(self.root / "watcher"))
        self.git(self.work, "update-index", "--fsmonitor")
        self.git(self.work, "status")
        self.write(self.work / "code.txt", "changed")
        self.kept("dirty=1 ")

    def test_changes_that_a_filter_takes_out_stay(self):
        for name, after in {"still set": "short", "no longer set": "other"}.items():
            with self.subTest(name):
                self.fresh_bench()
                self.filtered()
                self.git(self.work, "config", "--rename-section", "filter.short", f"filter.{after}")
                self.kept("dirty=0 unpushed=0 stash=0 remotes=1, the filter short may hide changes")

    def filtered(self):
        self.write(self.work / ".gitattributes", "*.txt filter=short\n")
        self.write(self.work / "code.txt", "code\n")
        self.git(self.work, "config", "filter.short.clean", "sed '/^result/d'")
        self.commit(self.work, "short files")
        self.git(self.work, "push", "-q")
        self.age(self.write(self.work / "code.txt", "code\nresult of a long run\n"), 60)
        self.git(self.work, "add", "code.txt")

    def test_a_filter_that_no_file_goes_through_does_not_count(self):
        self.write(self.work / ".gitattributes", "*.big filter=lfs\n*.txt -filter\n")
        pointer = f"version https://git-lfs.github.com/spec/v1\noid sha256:{'0' * 64}\nsize 5\n"
        self.write(self.work / "a.big", pointer)
        self.commit(self.work, "large files that were never fetched")
        self.git(self.work, "push", "-q")
        self.git(self.work, "config", "filter.short.clean", "cat")
        self.git(self.work, "config", "filter.lfs.clean", f"touch {self.work}/.git/written; cat")
        before = listing(self.work)
        self.run_program()
        self.assertEqual(before, listing(self.work))
        self.assertEqual(0, self.run_program("--apply").code)
        self.assertFalse(self.work.exists())

    def test_large_files_that_may_be_on_no_remote_stay(self):
        self.work_in(self.work / ".git" / "lfs" / "objects" / "aa" / "file")
        self.kept("large files of git lfs")
        shutil.rmtree(self.work / ".git" / "lfs")
        self.git(self.work, "config", "lfs.storage", "store")
        self.kept("large files of git lfs")

    def test_a_dry_run_writes_nothing_into_a_sparse_clone(self):
        self.write(self.work / "docs" / "page", "text")
        self.commit(self.work, "docs")
        self.git(self.work, "push", "-q")
        self.git(self.work, "sparse-checkout", "set", "--cone", "--sparse-index", "other")
        before = listing(self.work)
        self.run_program()
        self.assertEqual(before, listing(self.work))
        self.run_program("--apply")
        self.assertFalse(self.work.exists())

    def test_changes_that_a_mark_in_the_index_hides_stay(self):
        for mark in ("--skip-worktree", "--assume-unchanged"):
            with self.subTest(mark):
                self.fresh_bench()
                self.git(self.work, "update-index", mark, "code.txt")
                self.write(self.work / "code.txt", "my own")
                self.kept("dirty=1 ")

    def test_a_step_of_git_that_is_not_finished_stays(self):
        steps = (
            "rebase-apply",
            "rebase-merge",
            "sequencer",
            "CHERRY_PICK_HEAD",
            "REVERT_HEAD",
            "BISECT_LOG",
            "MERGE_HEAD",
            "locked",
        )
        for name in steps:
            with self.subTest(name):
                self.fresh_bench()
                self.write(self.work / ".git" / name, "work")
                self.kept(f"unfinished: {name}")

    def test_files_beside_a_clone_that_works_elsewhere_stay(self):
        self.git(self.work, "config", "core.worktree", str(self.clone(self.root / "elsewhere")))
        self.work_in(self.work / "new.txt")
        self.kept("git works in another folder")


class TestWhatGitRefuses(CloneCase):
    def test_a_clone_of_another_owner_stays(self):
        self.replace("runuser", f"export GIT_CONFIG_NOSYSTEM=1 GIT_TEST_ASSUME_DIFFERENT_OWNER=1\n{ANSWERS}")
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
        for name in ("find", "gzip", "tar", "bash", "env", "cat", "basename", "timeout"):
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
                self.fresh_bench()
                self.assert_kept(self.dirty_clone(name, "src", "pack"))

    def test_a_list_of_lenders_that_cannot_be_read_stops_nothing_else(self):
        text = self.work_in(self.root / "text")
        size = 2 << 20
        for name, make in (
            ("no path", lambda path: path.write_bytes(b"\0\0\0\0")),
            ("a link", lambda path: path.symlink_to(text)),
            ("too long", lambda path: path.write_text("/a\n" * size, encoding="utf-8")),
        ):
            with self.subTest(name):
                self.fresh_bench()
                broken = self.clone(self.tmp / "broken")
                make(broken / ".git" / "objects" / "info" / "alternates")
                self.work_in(self.tmp / "old")
                result = self.assert_kept(broken)
                self.assertFalse((self.tmp / "old").exists(), result.out)
                self.assertIn("broken/.git/objects/info/alternates", result.out.partition("PROPOSALS")[2])
                self.assertEqual((1, "ACTION_NEEDED=yes"), (result.code, result.last))

    def lender_and_reader(self):
        lender, reader = self.clone(self.tmp / "lender"), self.clones / "reader"
        self.git(self.root, "clone", "-q", "--shared", str(lender), str(reader))
        return lender, reader

    def assert_no_folder_goes(self, folder):
        result = self.assert_kept(folder)
        self.assertIn("not every clone says which others it reads from", result.line(folder.name))
        self.assertEqual((1, "ACTION_NEEDED=yes"), (result.code, result.last))

    def test_no_folder_goes_while_a_list_of_lenders_cannot_be_read(self):
        lender, reader = self.lender_and_reader()
        names = reader / ".git" / "objects" / "info" / "alternates"
        names.symlink_to(names.rename(self.root / "list"))
        self.assert_no_folder_goes(lender)
        self.git(reader, "log", "--oneline")

    @unittest.skipIf(os.getuid() == 0, "root can look into every folder")
    def test_no_folder_goes_while_a_place_of_clones_cannot_be_searched(self):
        lender, reader = self.lender_and_reader()
        reader.rename(self.clones / "closed")
        (self.clones / "closed").chmod(0)
        self.addCleanup((self.clones / "closed").chmod, 0o700)
        self.assert_no_folder_goes(lender)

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
        self.git(home, "commit-tree", "-m", "nothing names it", "HEAD^{tree}")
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

    def test_a_clone_whose_worktree_was_moved_away_stays(self):
        clone = self.clone(self.tmp / "needed")
        tree = clone / "tree"
        self.git(clone, "worktree", "add", "-q", "--detach", str(tree))
        self.write(clone / ".git" / "info" / "exclude", "tree\n")
        tree.rename(self.root / "tree")
        self.assertIn("its worktree is not where it was", self.assert_kept(clone).line("needed"))

    def test_a_clone_that_another_clone_reads_from_stays(self):
        lender = self.clone(self.tmp / "lender")
        for place in (self.clones / "reader", self.tmp / "reader"):
            with self.subTest(place.parent.name):
                self.git(self.root, "clone", "-q", "--shared", str(lender), str(place))
                self.commit(place, "own work")
                self.assertIn("another clone reads from it", self.assert_kept(lender).line("lender"))
                self.git(place, "log", "--oneline")
                shutil.rmtree(place)

    def test_a_repository_of_another_tool_stays(self):
        names = ("hg", "svn", "bzr", "pijul")
        for name in names:
            self.work_in(self.tmp / name / "project" / f".{name}" / "store")
        self.work_in(self.tmp / "darcs" / "_darcs" / "store")
        self.work_in(self.tmp / "fossil" / ".fslckout")
        result = self.assert_kept(self.tmp)
        for name in (*names, "darcs", "fossil"):
            self.assertIn("a repository that is not git", result.line(name))

    def parent_with_module(self):
        module = self.clone(self.root / "module")
        parent = self.clone(self.tmp / "parent")
        url = self.git(module, "remote", "get-url", "origin")
        self.git(parent, "submodule", "add", "-q", url, "module")
        self.commit(parent, "with a submodule")
        self.git(parent, "push", "-q")
        return parent

    def test_files_in_the_folder_of_a_submodule_that_was_never_fetched_stay(self):
        parent = self.parent_with_module()
        url = self.git(parent, "remote", "get-url", "origin")
        shutil.rmtree(parent)
        self.git(self.root, "clone", "-q", url, str(parent))
        self.work_in(parent / "module" / "mine.c")
        self.assertEqual("", self.git(parent, "status", "--porcelain", "--ignored"))
        self.assertIn("files in the empty submodule module", self.assert_kept(parent).line("parent"))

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
