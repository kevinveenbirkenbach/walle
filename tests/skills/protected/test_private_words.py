import importlib.util
import os
import re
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
    with unittest.mock.patch.object(sys, "path", [str(GUARD.parent), *sys.path]):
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
            '"text": "J\\xF6rgen"': 4,
            "J\\xc3\\xb6rgen": 4,
            "J\\303\\266rgen": 4,
            "joergen.local": 4,
            "Jo\u0308rgen": 4,
            "main  street 5": 5,
            "Hello\\nTim": 2,
            "Hello\\tTim": 2,
            "C:\\tim": 2,
            "\\ud801\\udc00\\ud801\\udc01": 6,
            "tower 3\\/4": 7,
            'villa \\"ruh\\"': 8,
            "Main\nStreet 5": 5,
            "# in Main\n# Street 5": 5,
            "main-street_5.html": 5,
            "?q=Main+Street%205": 5,
            "Main&nbsp;Street 5": 5,
            "in Main\\nStreet 5": 5,
            "MainStreet5": 5,
            "Rumpel\u00adstilz": 1,
            "Rumpel\ufe0fstilz": 1,
            "Rumpel\u3164stilz": 1,
            "Main\\u0020Street&nbsp;5": 5,
            "J%26ouml%3Brgen": 4,
            "J\u00f8rgen": 4,
            "for \u200bTim": 2,
        }
        for text, word in spellings.items():
            with self.subTest(text):
                self.commit(text=f"{text}\n")
                self.assert_stopped(self.push(MAIN), word)
                self.git(self.clone, "update-ref", "-d", "HEAD")

    def test_an_entry_counts_however_it_was_typed(self):
        self.words.write_text(
            "\ufeffJ. T.\nTi\u00adm\n\u200b\nHans-Peter\nMueller\n\U0001f98a\n",
            encoding="utf-8",
        )
        for text, word in {
            "J. T.": 1,
            "Tim": 2,
            "Hans Peter": 4,
            "Müller": 5,
            "\U0001f98a": 6,
        }.items():
            with self.subTest(text):
                self.commit(text=f"for {text}\n")
                self.assert_stopped(self.push(MAIN), word)
                self.git(self.clone, "update-ref", "-d", "HEAD")
        self.commit(text="for j, t in rows:\n")
        self.assertEqual(self.push(MAIN).returncode, 0)

    def test_every_new_file_name_is_read_as_a_whole(self):
        for name in ("Main Street 5 b/x.md", "a\tTim.md", "Main\nStreet 5.md"):
            with self.subTest(name):
                self.commit(name=name, text="")
                self.assertRegex(self.push(MAIN).stderr, "a file name: word [25]")
                self.git(self.clone, "update-ref", "-d", "HEAD")
                self.git(self.clone, "rm", "--quiet", "--cached", name)
        self.commit(name=os.fsdecode("für alle.md".encode("latin-1")))
        self.assertIn(".md: no text", self.push(MAIN).stderr)

    def test_a_commit_is_read_as_it_is_stored(self):
        self.git(self.clone, "config", "i18n.commitEncoding", "ISO-8859-1")
        self.commit(message="docs: for Jörgen")
        self.assert_stopped(self.push(MAIN), 4)
        self.git(self.clone, "commit", "--quiet", "--amend", "--message", "docs: für alle")
        done = self.push(MAIN)
        self.assert_stopped(done)
        self.assertIn("author or message: no text", done.stderr)
        told = self.home / "message"
        told.write_bytes("docs: für Jörgen\n".encode("latin-1"))
        self.git(self.clone, "commit", "--quiet", "--amend", "--file", str(told))
        self.assert_stopped(self.push(MAIN), 4)

    def test_what_git_shows_in_place_of_a_commit_hides_nothing(self):
        self.commit(message="docs: for Tim")
        tip = self.git(self.clone, "rev-parse", "HEAD")
        self.git(self.clone, "commit", "--quiet", "--amend", "--message", "docs: a note")
        self.git(self.clone, "replace", tip, "HEAD")
        self.assert_stopped(self.push(f"{tip}:refs/heads/main"), 2)

    def test_the_numbers_of_a_signature_are_no_words(self):
        self.commit()
        lines = ["gpgsig -----BEGIN SSH SIGNATURE-----", f"/Tim+{'A' * 60}", "Tim=", "-----END SSH SIGNATURE-----"]
        made = self.made_by_hand("\n ".join(lines))
        done = self.push(f"{made}:refs/heads/main")
        self.assertEqual(done.returncode, 0, done.stderr)

    def test_a_text_somebody_signed_is_read_like_any_other(self):
        self.commit()
        for kind in ("SIGNED MESSAGE", "SIGNATURE"):
            with self.subTest(kind):
                made = self.made_by_hand(f"note -----BEGIN PGP {kind}-----\n Rumpelstilz\n -----END PGP SIGNATURE-----")
                self.assert_stopped(self.push(f"{made}:refs/heads/main"), 1)

    def test_a_header_git_does_not_show_is_read_too(self):
        self.commit()
        made = self.made_by_hand("note for Rumpelstilz")
        self.assert_stopped(self.push(f"{made}:refs/heads/main"), 1)

    def made_by_hand(self, header):
        """
        Args:
            header: One more header for the newest commit.

        Returns:
            The commit that has it.
        """
        stored = self.git(self.clone, "cat-file", "commit", "HEAD")
        file = self.home / "commit"
        file.write_text(stored.replace("\n\n", f"\n{header}\n\n", 1) + "\n", encoding="utf-8")
        return self.git(self.clone, "hash-object", "-t", "commit", "-w", str(file))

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

    def test_a_file_that_is_no_text_stops_whatever_git_calls_it(self):
        pointer = b"version https://git-lfs.github.com/spec/v1\noid sha256:" + b"a" * 64 + b"\nsize 12\n"
        for name, content in (
            ("film.bin", pointer),
            ("note.txt", "für Jörgen\n".encode("latin-1")),
            ("late.txt", b"a" * 9000 + b"\x00Rumpelstilz\n"),
        ):
            with self.subTest(name):
                self.commit(name=name, text=content)
                done = self.push(MAIN)
                self.assert_stopped(done)
                self.assertIn(f"{name}: no text", done.stderr)
                self.git(self.clone, "update-ref", "-d", "HEAD")
                self.git(self.clone, "rm", "--quiet", "--cached", name)

    def test_a_phrase_across_two_lines_of_a_message(self):
        self.commit(message="docs: a note\n\nIt hangs in Main\nStreet 5.")
        self.assert_stopped(self.push(MAIN), 5)

    def test_half_a_phrase_that_completes_a_public_line(self):
        self.commit(text="It hangs in Main\n")
        self.assertEqual(self.push(MAIN).returncode, 0)
        self.commit(text="It hangs in Main\nStreet 5\n")
        done = self.push(MAIN)
        self.assertNotEqual(done.returncode, 0)
        self.assertIn("note.md: word 5", done.stderr)

    def test_a_public_phrase_may_move_with_its_file(self):
        self.commit(text="It hangs in Main\nStreet 5\n" + "a line\n" * 20)
        self.assertEqual(self.push("--no-verify", MAIN).returncode, 0)
        self.git(self.clone, "mv", "note.md", "moved.md")
        self.git(self.clone, "commit", "--quiet", "--message", "docs: move")
        self.git(self.clone, "checkout", "--quiet", "-b", "side", "HEAD^")
        self.commit(name="side.md")
        self.git(self.clone, "merge", "--quiet", "--no-edit", "@{-1}")
        done = self.push("HEAD:refs/heads/main")
        self.assertEqual(done.returncode, 0, done.stderr)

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
        for content in (None, b"\n \n", b"\0" * 20, b"J\xf6rgen\n"):
            with self.subTest(content):
                self.words.unlink(missing_ok=True)
                if content:
                    self.words.write_bytes(content)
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


class TestText(GuardCase):
    def test_a_draft_is_read_before_it_is_posted(self):
        draft = self.home / "body.md"
        draft.write_text("# Story\n\nFor Rumpelstilz.\n", encoding="utf-8")
        done = self.guard("text", draft)
        self.assertEqual(done.returncode, 1)
        self.assertIn("body.md:3: word 1", done.stderr)
        draft.write_text("# Story\n\nIt hangs in Main\n Street 5.\n", encoding="utf-8")
        self.assertIn("body.md:3: word 5", self.guard("text", draft).stderr)
        draft.write_text("# Story\n\nFor somebody.\n", encoding="utf-8")
        self.assertEqual(self.guard("text", draft).returncode, 0)


if __name__ == "__main__":
    unittest.main()
