import errno
import importlib.util
import os
import re
import shutil
import subprocess
import sys
import tempfile
import unittest
import unittest.mock
from pathlib import Path

SKILL = (
    Path(__file__).resolve().parents[3]
    / "inner"
    / "skills"
    / "home"
    / "walle-name-protect"
)
GUARD = SKILL / "scripts" / "private_words.py"
WORDS = "Rumpelstilz\nTim\n\nJörgen\nMain Street 5\n𐐀𐐁\nTower 3/4\nVilla \"Ruh\"\n"
HARMLESS = {
    "name": "note.md",
    "text": "hello\n",
    "message": "docs: add a note",
    "author": "walle <walle@example.org>",
}
MAIN = "HEAD:refs/heads/main"


def loaded():
    spec = importlib.util.spec_from_file_location("private_words", GUARD)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


class GuardCase(unittest.TestCase):
    def setUp(self):
        scratch = tempfile.TemporaryDirectory()
        self.addCleanup(scratch.cleanup)
        self.home = Path(scratch.name)
        self.words = self.home / "private" / "words.txt"
        self.words.parent.mkdir()
        self.words.write_text(WORDS, encoding="utf-8")
        self.clones = self.home / "clones"
        self.clones.mkdir()
        self.env = {
            **{
                key: value
                for key, value in os.environ.items()
                if not key.startswith("GIT_")
            },
            "HOME": str(self.home),
            "GIT_CONFIG_GLOBAL": str(self.home / "gitconfig"),
            "GIT_CONFIG_SYSTEM": os.devnull,
        }
        self.git(self.home, "config", "--global", "user.name", "walle")
        self.git(self.home, "config", "--global", "user.email", "walle@example.org")
        self.git(self.home, "init", "--quiet", "--bare", "remote.git")
        self.clone = self.new_clone("first")

    def run_in(self, folder, *command):
        return subprocess.run(
            command,
            cwd=folder,
            env=self.env,
            capture_output=True,
            text=True,
            check=False,
        )

    def git(self, folder, *args):
        done = self.run_in(folder, "git", *args)
        self.assertEqual(done.returncode, 0, done.stderr)
        return done.stdout.strip()

    def guard(self, *args):
        return self.run_in(
            self.home,
            sys.executable,
            str(GUARD),
            "--words",
            str(self.words),
            *map(str, args),
        )

    def new_clone(self, name):
        self.git(self.clones, "clone", "--quiet", str(self.home / "remote.git"), name)
        return self.clones / name

    def use_older_hook(self):
        hook = self.clone / ".git" / "hooks" / "pre-push"
        text = hook.read_text(encoding="utf-8")
        text = text.replace("# Param: $2 - its address\n", "")
        hook.write_text(text.replace('push "$2"', 'push "$1"'), encoding="utf-8")

    def commit(self, **changed):
        made = HARMLESS | changed
        file = self.clone / made["name"]
        file.parent.mkdir(exist_ok=True)
        text = made["text"]
        file.write_bytes(text if isinstance(text, bytes) else text.encode())
        self.git(self.clone, "add", made["name"])
        self.git(
            self.clone,
            "commit",
            "--quiet",
            "--author",
            made["author"],
            "--message",
            made["message"],
        )

    def push(self, *args):
        return self.run_in(self.clone, "git", "push", "origin", *args)

    def published(self):
        return self.git(
            self.home / "remote.git", "for-each-ref", "--format=%(refname)"
        ).splitlines()

    def assert_stopped(self, done, *words):
        self.assertNotEqual(done.returncode, 0)
        self.assertEqual(self.published(), [])
        for word in words:
            self.assertIn(f"word {word}", done.stderr)
        for secret in ("rumpelstilz", "jörgen", "main street"):
            self.assertNotIn(secret, done.stderr.casefold())


class TestPush(GuardCase):
    def setUp(self):
        super().setUp()
        self.assertEqual(self.guard("install", self.clones).returncode, 0)

    def test_a_push_without_a_private_word_goes_through(self):
        self.commit(text="It is time to sleep, said Tina.\n")
        done = self.push(MAIN)
        self.assertEqual(done.returncode, 0, done.stderr)
        self.assertEqual(self.published(), ["refs/heads/main"])

    def test_every_place_that_becomes_public_is_read(self):
        places = {
            "text": {"text": "A story for Rumpelstilz.\n"},
            "file name": {"name": "stories/rumpelstilz_1.md"},
            "empty file": {"name": "Rumpelstilz.txt", "text": ""},
            "message": {
                "message": "docs: a story\n\ndiff --git a/x b/x\nfor Rumpelstilz"
            },
            "author": {"author": "Rumpelstilz <r@example.org>"},
            "mail address": {"author": "walle <rumpelstilz@example.org>"},
        }
        for place, change in places.items():
            with self.subTest(place):
                self.commit(**change)
                self.assert_stopped(self.push(MAIN), 1)
                self.git(self.clone, "update-ref", "-d", "HEAD")
                self.git(self.clone, "rm", "--quiet", "-r", "--cached", ".")

    def test_the_name_of_the_branch_is_read(self):
        self.commit()
        self.assert_stopped(self.push("HEAD:refs/heads/story-for-rumpelstilz"), 1)

    def test_the_text_of_a_tag_is_read(self):
        self.commit()
        self.git(self.clone, "tag", "--annotate", "v1", "--message", "for Rumpelstilz")
        self.assert_stopped(self.push("v1"), 1)

    def test_a_word_a_later_commit_removes_still_stops(self):
        self.commit(text="for Rumpelstilz\n")
        self.commit(text="for somebody\n")
        self.assert_stopped(self.push(MAIN), 1)

    def test_taking_a_public_word_away_goes_through(self):
        self.commit(name="rumpelstilz.md", text="for Rumpelstilz\n")
        self.assertEqual(self.push("--no-verify", MAIN).returncode, 0)
        self.git(self.clone, "rm", "--quiet", "rumpelstilz.md")
        self.commit(text="for somebody\n")
        done = self.push(MAIN)
        self.assertEqual(done.returncode, 0, done.stderr)

    def test_only_the_place_the_push_goes_to_counts_as_public(self):
        self.commit(text="for Rumpelstilz\n")
        self.assertEqual(self.push("--no-verify", MAIN).returncode, 0)
        self.git(self.home, "init", "--quiet", "--bare", "public.git")
        public = str(self.home / "public.git")
        self.git(self.clone, "remote", "set-url", "--push", "origin", public)
        self.commit(text="for somebody\n")
        self.assertIn("word 1", self.push(MAIN).stderr)
        self.assertEqual(self.git(self.home / "public.git", "for-each-ref"), "")

    def test_an_older_hook_sends_nothing_until_the_set_up_ran_again(self):
        self.commit()
        self.use_older_hook()
        done = self.push(MAIN)
        self.assert_stopped(done)
        self.assertIn("Run the set-up", done.stderr)
        self.assertEqual(self.guard("install", self.clones).returncode, 0)
        self.assertEqual(self.push(MAIN).returncode, 0)

    def test_an_address_that_is_the_name_of_another_remote_stops(self):
        address = f"file://{self.home}/remote.git"
        self.git(self.clone, "remote", "set-url", "--push", "origin", address)
        self.commit(text="for Rumpelstilz\n")
        with (self.clone / ".git" / "config").open("a", encoding="utf-8") as config:
            config.write(f'[remote "{address}"]\n\turl = {self.clone}\n')
        done = self.push(MAIN)
        self.assert_stopped(done)
        self.assertIn("would ask another place", done.stderr)

    def test_a_rule_that_rewrites_the_address_stops(self):
        self.commit(text="for Rumpelstilz\n")
        self.assertEqual(self.push("--no-verify", MAIN).returncode, 0)
        private, public = self.home / "remote.git", self.home / "public.git"
        self.git(self.home, "init", "--quiet", "--bare", str(public))
        self.git(self.clone, "remote", "set-url", "origin", "alias:")
        self.git(self.clone, "config", f"url.{public}.pushInsteadOf", "alias:")
        self.git(self.clone, "config", f"url.{private}.insteadOf", str(public))
        self.commit(text="for somebody\n")
        done = self.push(MAIN)
        self.assertNotEqual(done.returncode, 0)
        self.assertIn("would ask another place", done.stderr)
        self.assertEqual(self.git(public, "for-each-ref"), "")

    def test_a_push_to_a_place_that_moved_on_stops_until_the_next_fetch(self):
        self.commit(text="for Rumpelstilz\n")
        self.assertEqual(self.push("--no-verify", MAIN).returncode, 0)
        first, self.clone = self.clone, self.new_clone("second")
        self.git(self.clone, "checkout", "--quiet", "-B", "main", "origin/main")
        self.commit(text="for somebody\n")
        self.assertEqual(self.push(MAIN).returncode, 0)
        self.clone = first
        self.commit(name="other.md")
        self.assertIn("word 1", self.push("HEAD:refs/heads/other").stderr)
        self.git(self.clone, "fetch", "--quiet", "origin")
        done = self.push("HEAD:refs/heads/other")
        self.assertEqual(done.returncode, 0, done.stderr)

    def test_other_spellings_are_found(self):
        spellings = {
            "Tim's room": 2,
            "Tims Zimmer": 2,
            "story_tim": 2,
            "JORGEN": 4,
            '"text": "J\\u00f6rgen"': 4,
            "Jo\u0308rgen": 4,
            "main  street 5": 5,
            "Hello\\nTim": 2,
            "Hello\\tTim": 2,
            "C:\\tim": 2,
            "\\ud801\\udc00\\ud801\\udc01": 6,
            "tower 3\\/4": 7,
            'villa \\"ruh\\"': 8,
        }
        for text, word in spellings.items():
            with self.subTest(text):
                self.commit(text=f"{text}\n")
                self.assert_stopped(self.push(MAIN), word)
                self.git(self.clone, "update-ref", "-d", "HEAD")

    def test_a_file_without_text_stops_until_somebody_looked_at_it(self):
        self.commit(name="photo.png", text=b"\x89PNG\x00Rumpelstilz\x00")
        done = self.push(MAIN)
        self.assert_stopped(done)
        self.assertIn("photo.png: no text", done.stderr)
        key, commit = done.stderr.split("push again with ")[1].split()[0].split("=")
        self.commit(name="second.png", text=b"\x89PNG\x00")
        self.env[key] = commit
        self.assert_stopped(self.push(MAIN))
        self.env[key] += f",{self.git(self.clone, 'rev-parse', 'HEAD')[:12]}"
        done = self.push(MAIN)
        self.assertEqual(done.returncode, 0, done.stderr)
        self.commit(text="for Rumpelstilz\n")
        self.assertIn("word 1", self.push(MAIN).stderr)

    def test_following_the_advice_each_time_ends_with_a_push(self):
        for name in ("first.png", "second.png"):
            self.commit(name=name, text=b"\x89PNG\x00")
            done = self.push(MAIN)
            self.assert_stopped(done)
            (self.env["WALLE_LOOKED"],) = re.findall(r"WALLE_LOOKED=(\S+)", done.stderr)
        done = self.push(MAIN)
        self.assertEqual(done.returncode, 0, done.stderr)

    def test_without_the_list_nothing_is_sent(self):
        self.commit()
        for content in (None, "\n \n"):
            with self.subTest(content):
                self.words.unlink(missing_ok=True)
                if content:
                    self.words.write_text(content, encoding="utf-8")
                self.assert_stopped(self.push(MAIN))

    def test_a_clone_made_later_is_guarded_too(self):
        self.clone = self.new_clone("second")
        self.commit(text="for Rumpelstilz\n")
        self.assert_stopped(self.push(MAIN), 1)

    def test_deleting_a_branch_goes_through(self):
        self.commit()
        self.push(MAIN)
        done = self.push("--delete", "main")
        self.assertEqual(done.returncode, 0, done.stderr)
        self.assertEqual(self.published(), [])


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


class TestText(GuardCase):
    def test_a_draft_is_read_before_it_is_posted(self):
        draft = self.home / "body.md"
        draft.write_text("# Story\n\nFor Rumpelstilz.\n", encoding="utf-8")
        done = self.guard("text", draft)
        self.assertEqual(done.returncode, 1)
        self.assertIn("body.md:3: word 1", done.stderr)
        draft.write_text("# Story\n\nFor somebody.\n", encoding="utf-8")
        self.assertEqual(self.guard("text", draft).returncode, 0)


if __name__ == "__main__":
    unittest.main()
