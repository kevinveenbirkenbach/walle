import os
import subprocess
import time
import unittest

from tests.agent._bench import BenchCase, contents


class ReportCase(BenchCase):
    def assert_failed(self, result):
        self.assertEqual((1, "ACTION_NEEDED=yes"), (result.code, result.last), result.out + result.err)
        self.assertEqual("1", result.record["rc"])

    def undeletable(self, folder):
        """Args:
            folder: the folder whose files cannot be deleted in this test.
        """
        if os.getuid() == 0:
            lock, unlock = ["chattr", "+i"], ["chattr", "-i"]
        else:
            lock, unlock = ["chmod", "a-w"], ["chmod", "u+w"]
        if subprocess.run([*lock, str(folder)], capture_output=True, check=False).returncode != 0:
            self.skipTest("this file system cannot protect a folder")
        self.addCleanup(subprocess.run, [*unlock, str(folder)], check=True)

    def wait_in_check(self):
        """Returns:
            A run that stands still in the middle of its checks, and the file
            that lets it go on.
        """
        self.clone(self.tmp / "m")
        waiting, go = self.root / "waiting", self.root / "go"
        self.during = f"touch {waiting}; while [ -e {waiting} ] && [ ! -e {go} ]; do sleep 0.02; done"
        process = self.start("--apply")
        self.addCleanup(process.kill)
        for _ in range(500):
            if waiting.exists():
                return process, go
            time.sleep(0.02)
        return self.fail("the run did not reach the check")


class TestFailedSteps(ReportCase):
    def test_a_failed_deletion_is_never_counted_and_the_others_go_on(self):
        self.work_in(self.tmp / "a")
        self.work_in(self.tmp / "b" / "locked" / "file")
        self.work_in(self.tmp / "c")
        self.undeletable(self.tmp / "b" / "locked")
        result = self.run_program("--apply")
        self.assert_failed(result)
        self.assertRegex(result.out, r"FAILED b 4B \(not deleted: (Operation not permitted|Permission denied): file\)")
        self.assertIn("deleted 2 entries, 8B", result.out)
        self.assertEqual("2", result.record["deleted"])
        self.assertEqual(["b"], os.listdir(self.tmp))

    def test_docker_that_does_not_answer_is_a_failed_step(self):
        (self.root / "docker" / "table").unlink()
        self.assert_failed(self.run_program("--apply"))

    def test_a_strange_answer_of_docker_does_not_stop_the_steps_after_it(self):
        self.docker(("Images", "lots"))
        result = self.run_program("--apply")
        self.assert_failed(result)
        self.assertIn("FAILED docker", result.out)
        self.assertIn("6. clones", result.out)

    def test_a_program_that_never_ends_is_a_failed_step(self):
        self.constants["PATIENCE"] = ("timeout", "-k", "1", "1")
        began = self.root / "began"
        self.replace("docker", "never_ends", other=began)
        self.work_in(self.tmp / "old")
        result = self.run_program("--apply")
        self.assertTrue(began.exists())
        self.assert_failed(result)
        self.assertIn("docker not readable", result.out)
        self.assertIn("Disk /", result.out)

    def test_a_missing_folder_is_named_and_the_other_steps_run(self):
        for name in ("data/logs", "data/sessions", "clones"):
            with self.subTest(name):
                self.setUp()
                self.work_in(self.tmp / "old")
                (self.root / name).rmdir()
                result = self.run_program("--apply")
                self.assert_failed(result)
                self.assertIn(name, result.out)
                self.assertEqual([], os.listdir(self.tmp))
                self.assertIn("Disk /:", result.out)

    def test_an_output_that_cannot_be_written_is_a_failure(self):
        self.work_in(self.tmp / "old")
        with open("/dev/full", "w", encoding="utf-8") as full:
            self.stdout = full
            process = self.start("--apply")
            process.communicate()
        self.assertNotEqual(0, process.returncode)
        self.assertEqual(("1", "1"), (self.record()["rc"], self.record()["deleted"]))

    def test_a_record_that_cannot_be_written_leaves_no_old_one_behind(self):
        self.run_program()
        (self.program / ".last-run.tmp").mkdir()
        result = self.run_program()
        self.assertEqual((1, "ACTION_NEEDED=yes", {}), (result.code, result.last, result.record))

    def test_a_run_that_is_killed_does_not_look_like_a_good_one(self):
        self.run_program()
        process, go = self.wait_in_check()
        process.kill()
        result = self.finish(process)
        go.touch()
        self.assertEqual(("unknown", "1"), (result.record["ACTION_NEEDED"], result.record["rc"]))


class TestNames(ReportCase):
    def test_every_entry_has_one_line_whatever_its_name_is(self):
        names = ("a\nACTION_NEEDED=no", "b|c", "d\udcff", "\u202ee", "\x1b[2Kf")
        for name in names:
            self.work_in(self.tmp / name)
        result = self.run_program("--apply")
        self.assertEqual((0, []), (result.code, os.listdir(self.tmp)), result.err)
        self.assertEqual(len(names), len([line for line in result.lines if line.startswith("   DELETED ")]))
        self.assertEqual("ACTION_NEEDED=yes", result.last)
        self.assertNotIn("ACTION_NEEDED=no", result.lines)
        self.assertTrue(all(line.isprintable() for line in result.lines))


class TestTwoRuns(ReportCase):
    def test_a_second_run_at_the_same_time_does_nothing(self):
        process, go = self.wait_in_check()
        self.work_in(self.tmp / "a")
        self.during = ""
        before = contents(self.tmp)
        second = self.run_program("--apply")
        self.assertEqual((1, "ACTION_NEEDED=yes"), (second.code, second.last), second.err)
        self.assertEqual(before, contents(self.tmp))
        go.touch()
        first = self.finish(process)
        self.assertEqual((0, "1", "0"), (first.code, first.record["deleted"], first.record["rc"]), first.err)
        self.assertEqual(["a"], os.listdir(self.tmp))
        self.assertEqual(0, self.run_program("--apply").code)
        self.assertEqual([], os.listdir(self.tmp))


if __name__ == "__main__":
    unittest.main()
