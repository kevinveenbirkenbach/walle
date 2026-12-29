import errno
import shutil
import unittest
import unittest.mock
from pathlib import Path

from .test_private_words import MAIN, GuardCase, loaded


class TestInstall(GuardCase):
    def test_another_hook_stays_and_is_reported(self):
        hook = self.clone / ".git" / "hooks" / "pre-push"
        shutil.copy(Path(__file__).parent / "stubs" / "ok.sh", hook)
        done = self.guard("install", self.clones)
        self.assertEqual(done.returncode, 1)
        self.assertIn(str(hook), done.stderr)
        self.assertEqual(hook.read_text(encoding="utf-8"), "#!/bin/sh\nexit 0\n")

    def test_a_shared_folder_for_hooks_is_guarded(self):
        shared = self.home / "shared"
        self.git(self.home, "config", "--global", "core.hooksPath", str(shared))
        done = self.guard("install", self.clones)
        self.assertEqual(done.returncode, 0, done.stderr)
        for clone in (self.clone, self.new_clone("second")):
            with self.subTest(clone.name):
                self.clone = clone
                self.commit(text="for Rumpelstilz\n")
                self.assert_stopped(self.push(MAIN), 1)

    def test_a_folder_for_hooks_inside_each_new_clone_is_named(self):
        self.git(self.home, "config", "--global", "core.hooksPath", ".git/own-hooks")
        done = self.guard("install", self.clones)
        self.assertEqual(done.returncode, 1)
        self.assertIn("every new clone is not guarded", done.stderr)
        self.assertIn(f"guarded: {self.clone}", done.stdout)

    def test_an_older_template_does_not_hide_a_clone_made_later(self):
        older = self.home / "older"
        older.mkdir()
        (older / "config").write_text(f"[core]\n\thooksPath = {self.home / 'shared'}\n", encoding="utf-8")
        self.git(self.home, "config", "--global", "init.templateDir", str(older))
        self.assertEqual(self.guard("install", self.clones).returncode, 0)
        self.clone = self.new_clone("second")
        self.commit(text="for Rumpelstilz\n")
        self.assert_stopped(self.push(MAIN), 1)

    def test_a_clone_with_hooks_among_its_own_files_is_named(self):
        self.git(self.clone, "config", "core.hooksPath", ".githooks")
        done = self.guard("install", self.clones)
        self.assertEqual(done.returncode, 1)
        self.assertIn(f"{self.clone} is not guarded", done.stderr)
        self.assertFalse((self.clone / ".githooks").exists())

    def test_a_hook_that_was_joined_by_hand_stays(self):
        self.assertEqual(self.guard("install", self.clones).returncode, 0)
        hook = self.clone / ".git" / "hooks" / "pre-push"
        joined = hook.read_text(encoding="utf-8").replace("exec ", "check-size\n")
        hook.write_text(joined, encoding="utf-8")
        done = self.guard("install", self.clones)
        self.assertEqual(done.returncode, 1)
        self.assertIn("still calls the guard", done.stderr)
        self.assertEqual(hook.read_text(encoding="utf-8"), joined)

    def test_a_folder_that_takes_no_hook_is_named_and_the_others_are_guarded(self):
        hooks = self.clone / ".git" / "hooks"
        shutil.rmtree(hooks)
        hooks.write_text("no folder", encoding="utf-8")
        second = self.new_clone("second")
        done = self.guard("install", self.clones)
        self.assertEqual(done.returncode, 1)
        self.assertIn(f"{self.clone} is not guarded", done.stderr)
        self.assertIn(f"guarded: {second}", done.stdout)

    def test_a_second_working_folder_is_guarded_too(self):
        self.commit()
        self.git(self.clone, "worktree", "add", "--quiet", str(self.clones / "beside"))
        done = self.guard("install", self.clones)
        self.assertEqual(done.returncode, 0, done.stderr)
        self.assertIn(f"guarded: {self.clones / 'beside'}", done.stdout)

    def test_it_can_run_again(self):
        for _ in range(2):
            done = self.guard("install", self.clones)
            self.assertEqual(done.returncode, 0, done.stderr)
            self.assertIn(str(self.clone), done.stdout)

    def test_a_missing_folder_is_an_error(self):
        self.assertEqual(self.guard("install", self.home / "nowhere").returncode, 1)


    def test_a_copy_that_fails_half_way_leaves_the_old_hook(self):
        guard = loaded()
        folder = self.home / "hooks"
        folder.mkdir()
        earlier = guard.own_hooks()[1]
        (folder / "pre-push").write_text(earlier, encoding="utf-8")

        def disk_full(source, target):
            Path(target).write_bytes(Path(source).read_bytes()[:40])
            raise OSError(errno.ENOSPC, "No space left on device")

        with unittest.mock.patch.object(guard.shutil, "copyfile", disk_full):
            self.assertIn("not guarded", guard.guard("first", folder))
        self.assertEqual([path.name for path in folder.iterdir()], ["pre-push"])
        self.assertEqual((folder / "pre-push").read_text(encoding="utf-8"), earlier)


if __name__ == "__main__":
    unittest.main()
