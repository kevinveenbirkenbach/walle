import gzip
import os
import pwd
import re
import tarfile
import time
import unittest
from operator import itemgetter

from tests.agent._bench import DAY, BenchCase, contents, later, listing

PRIVATE = ("state.db", "vault/keys", "memories/day.md", "skills/walk/SKILL.md", "SOUL.md", "skills/walk/run.log.1")


class TestWhenItActs(BenchCase):
    def setUp(self):
        super().setUp()
        self.old = self.work_in(self.tmp / "old.txt")

    def test_without_an_argument_it_deletes_nothing(self):
        result = self.run_program()
        self.assertTrue(self.old.exists())
        self.assertEqual("would delete old.txt 4B", result.line("old.txt").strip())
        self.assertEqual("DRY-RUN", result.record["mode"])

    def test_apply_acts_at_once(self):
        result = self.run_program("--apply")
        self.assertFalse(self.old.exists())
        self.assertEqual((0, "APPLY", "1"), (result.code, result.record["mode"], result.record["deleted"]))

    def test_auto_acts_only_while_apply_enabled_lies_next_to_it(self):
        self.assert_kept_by(self.old, "--auto")
        self.work_in(self.program / "apply.enabled")
        self.run_program("--auto")
        self.assertFalse(self.old.exists())

    def test_an_unknown_argument_is_named_and_nothing_happens(self):
        result = self.assert_kept_by(self.old, "--apply", "--dry-run")
        self.assertIn("--dry-run", result.err)
        self.assertEqual((1, "ACTION_NEEDED=yes", "1"), (result.code, result.last, result.record["rc"]))

    def test_the_dry_run_changes_nothing_at_all(self):
        clone = self.clone(self.tmp / "clone")
        self.clone(self.clones / "clone")
        os.utime(clone / "code.txt")
        self.age(self.work_in(self.data / "logs" / "a.log.1"), 20)
        self.age(self.work_in(self.data / "sessions" / "old.json"), 100)
        self.now = later(30, 3)
        folders = (self.tmp, self.data, self.clones, self.root / "remotes", self.root / "home")
        before = [listing(folder) for folder in folders]
        for argv in ((), ("--auto",)):
            result = self.run_program(*argv)
            self.assertEqual(0, result.code, result.out + result.err)
            self.assertEqual(before, [listing(folder) for folder in folders])


class TestTempDirectory(BenchCase):
    def test_entries_of_another_user_stay(self):
        work = self.work_in(self.tmp / "work.txt")
        self.constants["AGENT_USER"] = next(user.pw_name for user in pwd.getpwall() if user.pw_uid != os.getuid())
        result = self.assert_kept(work)
        self.assertEqual("", result.line("work.txt"))

    def test_only_what_is_older_than_three_days_goes(self):
        young = self.age(self.work_in(self.tmp / "young"), 2.9)
        self.age(self.work_in(self.tmp / "old"), 3.1)
        self.assert_kept(young)
        self.assertEqual(["young"], os.listdir(self.tmp))

    def test_one_young_file_deep_inside_keeps_the_whole_folder(self):
        folder = self.tmp / "folder"
        self.work_in(folder / "a" / "old")
        self.age(self.work_in(folder / "a" / "b" / "c" / "d" / "e" / "f" / "young"), 1)
        self.assert_kept(folder)

    def test_a_folder_that_arrived_today_with_old_dates_stays(self):
        self.now = later(0, self.today())
        self.uptime_ahead = 0
        folder = self.work_in(self.tmp / "unpacked" / "notes").parent
        for path in (folder / "notes", folder):
            self.age(path, 400)
        self.assert_kept(folder)

    def test_names_that_are_never_touched(self):
        names = (".hidden", "walle-cleanup-old", "hermes-snap-1")
        for name in names:
            self.work_in(self.tmp / name / "file")
        self.assert_kept(self.tmp)

    def test_the_temp_directory_is_never_guessed(self):
        for limited in (False, True):
            result = self.show_constant("TMP_DIR", limited)
            self.assertEqual(os.path.join(os.sep, "tmp"), result.stdout.strip(), result.stderr)


class TestLogsAndSessions(BenchCase):
    def test_a_rotated_log_older_than_14_days_is_packed_and_keeps_every_line(self):
        logs = self.data / "logs"
        for name, days in (("a.log.1", 13), ("a.log.2", 15), ("a.log", 15), ("deep/b.log.7", 15)):
            self.age(self.write(logs / name, f"lines of {name}"), days)
        self.assertEqual(0, self.run_program("--apply").code)
        self.assertEqual({"a.log", "a.log.1", "a.log.2.gz", "deep"}, set(os.listdir(logs)))
        self.assertEqual(b"lines of a.log.2", gzip.decompress((logs / "a.log.2.gz").read_bytes()))
        self.assertEqual(b"lines of deep/b.log.7", gzip.decompress((logs / "deep" / "b.log.7.gz").read_bytes()))

    def sessions(self):
        folder = self.data / "sessions"
        self.age(self.write(folder / "old.json", "long ago"), 91)
        self.age(self.write(folder / "new.json", "lately"), 89)
        return folder

    def test_sessions_older_than_90_days_are_exported_in_the_first_week_and_stay(self):
        for day in (1, 7):
            with self.subTest(day):
                self.setUp()
                self.now = later(30, day)
                result = self.assert_kept(self.sessions())
                self.assertEqual(0, result.code, result.out)
                (archive,) = (self.data / "archive").iterdir()
                self.assertRegex(archive.name, r"^sessions-\d{8}\.tar\.gz$")
                with tarfile.open(archive) as pack:
                    (member,) = pack.getmembers()
                    self.assertEqual("old.json", os.path.basename(member.name))
                    self.assertEqual(b"long ago", pack.extractfile(member).read())

    def test_after_the_first_week_no_session_is_exported(self):
        self.now = later(30, 8)
        self.assert_kept(self.sessions())
        self.assertFalse((self.data / "archive").exists())


class TestWhatIsOnlyReported(BenchCase):
    def test_docker_is_only_asked_never_changed(self):
        self.docker(("Images", "6GB (90%)"), ("Containers", "9GB"), ("Build Cache", "2.5GB"))
        result = self.run_program("--apply")
        asked = {line for line in self.calls() if line.startswith("docker")}
        self.assertEqual({"system df", "ps --all", "volume ls"}, {" ".join(line.split()[1:3]) for line in asked})
        self.assertIn("docker images reclaimable 6GB", result.out)
        self.assertIn("docker build cache reclaimable 2.5GB", result.out)
        self.assertNotIn("containers reclaimable", result.out)

    def test_an_idle_clean_clone_is_proposed_and_stays(self):
        self.clone(self.clones / "idle")
        result = self.assert_kept(self.clones)
        self.assertIn("clone idle is clean and pushed", result.out)

    def test_only_an_idle_clone_that_nobody_uses_is_proposed(self):
        clone = self.clone(self.clones / "idle")
        for days, proposed in ((13, False), (15, True)):
            with self.subTest(days):
                self.now = time.time() + days * DAY
                self.assertEqual(proposed, "deletion candidate" in self.run_program().out)
        with (clone / "code.txt").open("rb"):
            self.assertNotIn("deletion candidate", self.run_program().out)
        self.containers({"Mounts": [{"Source": str(clone)}], "Config": {"Labels": None}})
        result = self.run_program()
        self.assertNotIn("deletion candidate", result.out)
        self.assertIn("no candidate for deletion: a container uses it", result.out)

    def test_the_limits_are_the_ones_of_the_page(self):
        limits = {"DISK_LIMIT_PERCENT": "80", "IMAGES_LIMIT_GB": "5", "CACHE_LIMIT_GB": "2", "entries.PATIENCE[-1]": "7200"}
        self.assertEqual(limits, {name: self.show_constant(name, False).stdout.strip() for name in limits})

    def test_a_link_to_a_clone_does_not_stop_the_step(self):
        self.clone(self.clones / "b")
        (self.clones / "a").symlink_to("b")
        result = self.run_program("--apply")
        self.assertEqual(0, result.code, result.out)
        self.assertIn("clean and pushed", result.line("a"))
        self.assertIn("clean and pushed", result.line("b"))

    def test_the_reason_why_a_clone_stays_is_shown(self):
        clone = self.clone(self.clones / "home")
        self.git(clone, "worktree", "add", "-q", "--detach", str(self.root / "tree"))
        inner = self.clone(self.clones / "outer") / "node_modules" / "inner"
        self.work_in(self.clone(inner) / "new.txt")
        out = self.run_program().out
        self.assertIn("a worktree in another place needs it", out)
        self.assertIn("clone node_modules/inner: dirty=1", out)

    def test_a_full_disk_is_reported(self):
        self.assertNotIn("disk usage", self.run_program().out)
        self.constants["DISK_LIMIT_PERCENT"] = 0
        result = self.run_program()
        self.assertIn("disk usage", result.out)
        self.assertEqual((0, "ACTION_NEEDED=yes"), (result.code, result.last))

    def test_a_clone_with_work_is_not_proposed(self):
        self.work_in(self.clone(self.clones / "ignored") / "notes.db")
        left = self.clone(self.clones / "left")
        self.git(left, "checkout", "-q", "--detach")
        self.commit(left, "on no branch")
        result = self.assert_kept(self.clones)
        for name in ("ignored", "left"):
            self.assertTrue(result.line(name).endswith("KEEP (open work)"), result.out)
        self.assertEqual("ACTION_NEEDED=no", result.last)

    def test_the_private_files_of_hermes_are_never_touched(self):
        for name in PRIVATE:
            self.age(self.work_in(self.data / name), 400)
        self.now = later(30, 3)
        self.age(self.work_in(self.data / "sessions" / "old.json"), 100)
        before = {name: contents(self.data / name) for name in PRIVATE}
        self.run_program("--apply")
        self.assertEqual(before, {name: contents(self.data / name) for name in PRIVATE})


class TestLastRun(BenchCase):
    def test_a_quiet_run_ends_with_no_and_a_deletion_with_yes(self):
        for name, needed, deleted in (("young", "no", "0"), ("old", "yes", "1")):
            with self.subTest(name):
                self.age(self.work_in(self.tmp / name), 1 if name == "young" else 5)
                result = self.run_program("--apply")
                self.assertEqual(f"ACTION_NEEDED={needed}", result.last)
                expected = {"mode": "APPLY", "deleted": deleted, "ACTION_NEEDED": needed, "rc": "0"}
                self.assertEqual(expected, {name: result.record[name] for name in expected})

    def test_the_dry_run_counts_what_would_go(self):
        self.work_in(self.tmp / "old")
        self.assertEqual(("DRY-RUN", "1"), itemgetter("mode", "deleted")(self.run_program().record))

    def test_the_file_keeps_its_three_lines(self):
        self.run_program()
        path = self.program / "last-run.txt"
        self.assertEqual(0o644, path.stat().st_mode & 0o777)
        text = path.read_text(encoding="utf-8")
        day = r"\d{4}-\d\d-\d\dT\d\d:\d\d:\d\d\+00:00"
        self.assertRegex(text, re.compile(rf"\Atime={day}\nmode=DRY-RUN deleted=0\nACTION_NEEDED=no rc=0\n\Z"))


if __name__ == "__main__":
    unittest.main()
