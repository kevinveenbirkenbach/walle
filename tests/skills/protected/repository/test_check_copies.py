import json
import os
import subprocess
import unittest
import unittest.mock
from pathlib import Path

from tests.skills.protected.repository import _servers as invented
from tests.skills.protected.repository._bench import (
    HOUR,
    ROOT,
    TwoServers,
    check_copies,
)

LAMP, HOUSE = "robot/lamp", "owner/house"


class CopiesTest(TwoServers):
    def assert_red(self, name, *words):
        status, found = self.colours()
        self.assertEqual((status, found[name][0]), (1, "red"), found)
        for word in words:
            self.assertIn(word, found[name][1])
        return found

    def two_commits_seen(self):
        first = invented.git(self.lamp, "rev-parse", "main").decode().strip()
        good = invented.commit(self.lamp, "second")
        self.mirror()
        self.colours()
        return first, good

    def test_the_same_on_both_servers_is_green(self):
        status, found = self.colours()
        self.assertEqual((status, {name: each[0] for name, each in found.items()}), (0, {LAMP: "green", HOUSE: "green"}))

    def test_a_new_repository_without_a_copy_is_red_until_the_copy_is_there(self):
        fork = invented.make(self.away, "robot/fork")
        found = self.assert_red("robot/fork", "no copy")
        self.assertEqual(found[LAMP][0], "green")
        invented.mirror(fork, self.home.root / "robot" / "fork.git")
        self.assertEqual(self.colours()[0], 0)

    def test_a_copy_is_red_once_it_stands_still_for_a_day(self):
        self.colours()
        for text in ("second", "third"):
            invented.commit(self.lamp, text)
            status, found = self.colours()
            self.assertEqual((status, found[LAMP][0]), (0, "behind"))
            self.later(12)
        self.assert_red(LAMP, "old")
        self.mirror()
        self.assertEqual(self.colours()[1][LAMP][0], "green")

    def test_red_begins_with_the_look_of_the_next_day_and_not_before(self):
        self.colours()
        invented.commit(self.lamp, "second")
        self.colours()
        for hours, colour in ((22, "behind"), (1.999, "red")):
            self.later(hours)
            self.assertEqual(self.colours()[1][LAMP][0], colour)

    def test_a_copy_that_follows_a_busy_repository_is_never_red(self):
        for number in range(4):
            invented.commit(self.lamp, f"day {number}")
            self.assertEqual(self.colours()[1][LAMP][0], "behind")
            self.mirror()
            self.later(30)

    def test_a_missing_and_a_left_over_branch_count_like_an_old_one(self):
        invented.commit_on(self.lamp, "idea", "idea", "main")
        self.assertEqual(self.colours()[1][LAMP][0], "behind")
        self.mirror()
        self.assertEqual(self.colours()[1][LAMP][0], "green")
        invented.git(self.lamp, "update-ref", "-d", "refs/heads/idea")
        self.assertEqual(self.colours()[1][LAMP][0], "behind")
        self.later(24)
        self.assert_red(LAMP, "old")

    def test_a_rewritten_history_is_red_and_names_the_last_good_commit(self):
        first, good = self.two_commits_seen()
        invented.commit_on(self.lamp, "other", "main", first)
        self.mirror()
        for _look in range(2):
            self.later(24)
            self.assert_red(LAMP, good[:12])
        self.assertEqual(self.colours("--accept", LAMP)[1][LAMP][0], "green")
        self.assertEqual(self.colours()[0], 0)

    def test_an_older_state_and_an_emptied_repository_are_rewritten_too(self):
        first, good = self.two_commits_seen()
        invented.git(self.lamp, "update-ref", "refs/heads/main", first)
        self.assert_red(LAMP, good[:12])
        invented.git(self.lamp, "update-ref", "-d", "refs/heads/main")
        self.assert_red(LAMP, good[:12])

    def test_going_on_and_a_new_name_of_the_main_branch_are_fine(self):
        self.colours()
        invented.commit(self.lamp, "second")
        invented.commit_on(self.lamp, "third", "trunk", "main")
        invented.git(self.lamp, "symbolic-ref", "HEAD", "refs/heads/trunk")
        invented.git(self.lamp, "update-ref", "-d", "refs/heads/main")
        self.mirror()
        self.assertEqual(self.colours()[1][LAMP][0], "green")

    def test_a_repository_that_is_gone_is_red_and_the_copy_stays(self):
        good = invented.git(self.lamp, "rev-parse", "main").decode().strip()
        self.colours()
        self.gone(self.lamp)
        self.assert_red(LAMP, "gone", good[:12])
        self.assertTrue(self.copy.is_dir())
        self.assertNotIn(LAMP, self.colours("--accept", LAMP)[1])

    def test_a_repository_that_belongs_to_somebody_else_now_is_red_although_its_old_address_leads_there(self):
        _first, good = self.two_commits_seen()
        self.gone(self.lamp)
        thief = invented.make(self.away, "thief/lamp")
        self.away.moved = {LAMP: "thief/lamp"}
        invented.mirror(thief, self.copy)
        self.assert_red(LAMP, "moved away", good[:12])

    def test_a_rewritten_history_is_told_although_the_other_server_is_silent(self):
        first, good = self.two_commits_seen()
        invented.commit_on(self.lamp, "other", "main", first)
        self.home.instead = (503, b"")
        self.assert_red(LAMP, "gone from its history", good[:12])

    def test_another_main_branch_is_no_rewritten_history(self):
        invented.commit_on(self.lamp, "develop", "develop", "main")
        invented.commit(self.lamp, "second")
        self.mirror()
        self.colours()
        invented.git(self.lamp, "symbolic-ref", "HEAD", "refs/heads/develop")
        for _look in range(2):
            self.assertEqual(self.colours()[1][LAMP][0], "green")

    def test_a_rewritten_main_branch_is_red_although_another_one_still_holds_the_old_history(self):
        first, good = self.two_commits_seen()
        invented.git(self.lamp, "branch", "backup", "main")
        invented.git(self.lamp, "symbolic-ref", "HEAD", "refs/heads/backup")
        invented.commit_on(self.lamp, "other", "main", first)
        self.mirror()
        self.assert_red(LAMP, "gone from its history", good[:12])

    def test_a_silent_server_is_unknown_and_red_after_a_day(self):
        self.colours()
        for server, told in ((self.home, "copies"), (self.away, "made")):
            for answer in ((503, b""), (200, b"<html>sign in</html>"), (200, b"001e# service=git-upload-pack\n0000")):
                with self.subTest(server=told, answer=answer):
                    server.instead = answer
                    status, found = self.colours()
                    self.assertEqual((status, found[LAMP][0]), (0, "unknown"))
                    self.later(24)
                    self.assert_red(LAMP, told)
                    server.instead = None
                    self.assertEqual(self.colours()[0], 0)

    def test_a_list_that_does_not_come_is_unknown_and_known_ones_are_still_looked_at(self):
        self.colours()
        self.gone(self.copy)
        listed = unittest.mock.patch.object(check_copies.servers, "listed", side_effect=check_copies.servers.Silent)
        with listed:
            found = self.assert_red(LAMP, "no copy")
        self.assertEqual(found["robot"][0], "unknown")

    def test_an_account_that_is_gone_is_red(self):
        self.colours()
        self.gone(self.away.root / "robot")
        self.assertEqual(self.assert_red("robot", "gone")[LAMP][0], "red")

    def test_an_exception_is_printed_with_its_reason_and_not_looked_at(self):
        invented.make(self.away, "robot/huge")
        self.settings('huge = "a copy of it lies elsewhere"')
        status, found = self.colours()
        self.assertEqual((status, found["robot/huge"]), (0, ("except", "a copy of it lies elsewhere")))
        self.assertNotIn("huge", " ".join(path for path, _ in self.home.asked + self.away.asked))

    def test_an_exception_without_a_reason_is_refused(self):
        self.settings('huge = " "')
        self.assertEqual(self.run_check()[0], 1)

    def test_more_than_one_page_of_repositories_and_no_private_one(self):
        for name in ("a", "b", "c"):
            invented.make(self.away, f"robot/{name}")
        self.away.private = {"b"}
        with unittest.mock.patch.object(check_copies.servers, "PAGE", 2):
            self.assertEqual(set(self.colours()[1]), {LAMP, HOUSE, "robot/a", "robot/c"})

    def test_a_name_that_leads_elsewhere_is_no_usable_list(self):
        for name in ("..", "a/b", "x?y", "a b"):
            with self.subTest(name=name):
                self.away.instead = (200, b'[{"name": "%s", "private": false, "fork": false}]' % name.encode())
                self.assertEqual(self.colours()[1]["robot"][0], "unknown")


class NoKeyTest(TwoServers):
    def test_no_request_carries_a_key_even_when_git_knows_one(self):
        config = self.root / "gitconfig"
        config.write_text('[http]\n\textraHeader = "Authorization: Basic c2VjcmV0"\n', encoding="utf-8")
        one = {"GIT_CONFIG_COUNT": "1", "GIT_CONFIG_KEY_0": "http.extraHeader", "GIT_CONFIG_VALUE_0": "Authorization: Basic c2VjcmV0"}
        with unittest.mock.patch.dict(os.environ, {"GIT_CONFIG_GLOBAL": str(config), **one}):
            self.colours()
            invented.commit(self.lamp, "second")
            self.colours()
        asked = [headers for _path, headers in self.home.asked + self.away.asked]
        self.assertTrue(any("git/" in headers["User-Agent"] for headers in asked))
        self.assertEqual([headers for headers in asked if "Authorization" in headers], [])

    def test_a_login_that_lies_on_this_computer_is_sent_to_nobody(self):
        (self.root / ".netrc").write_text("machine 127.0.0.1 login robot password invented\n", encoding="utf-8")
        self.colours()
        invented.commit(self.lamp, "second")
        self.away.locked = True
        with unittest.mock.patch.dict(os.environ, {"HOME": str(self.root)}):
            self.assertEqual(self.colours()[1][LAMP][0], "unknown")
        self.assertEqual([headers for _path, headers in self.away.asked if "Authorization" in headers], [])

    def test_an_address_with_a_login_is_refused_and_not_printed(self):
        status, shown = self.run_check(copies="https://robot:hunter2@git.example.org/robot")
        self.assertEqual(status, 1)
        self.assertNotIn("hunter2", shown)

    def test_what_a_server_calls_its_branches_is_not_printed(self):
        invented.commit_on(self.lamp, "x", "say-hunter2", "main")
        self.assertNotIn("hunter2", self.run_check()[1])

    def test_an_address_that_is_none_is_refused(self):
        for copies in (" ", "git.example.org/robot", "https://git.example.org", "file:///etc", "https://git.example.org/a?b"):
            with self.subTest(copies=copies):
                self.assertEqual(self.run_check(copies=copies)[0], 1)

    def test_the_server_where_the_repositories_are_made_is_no_place_for_copies(self):
        status, shown = self.run_check(copies=f"{self.away.address}/robot")
        self.assertEqual(status, 1)
        self.assertIn("COPIES", shown)

    def test_a_repository_that_a_hook_names_is_left_alone(self):
        bystander = invented.make(self.home, "nobody/else")
        before = {each: each.read_bytes() for each in bystander.rglob("*") if each.is_file()}
        with unittest.mock.patch.dict(os.environ, {"GIT_DIR": str(bystander)}):
            self.colours("--private", str(self.house))
            invented.commit(self.lamp, "second")
            self.colours()
        self.assertEqual({each: each.read_bytes() for each in bystander.rglob("*") if each.is_file()}, before)


class MemoryTest(TwoServers):
    def test_a_damaged_memory_is_named_and_kept(self):
        self.colours()
        path = self.root / "memory" / "copies.json"
        for text in ("{", "[]", "{}"):
            path.write_text(text, encoding="utf-8")
            status, shown = self.run_check()
            self.assertEqual((status, path.read_text(encoding="utf-8")), (1, text))
            self.assertIn(str(path), shown)

    def test_accepting_something_unknown_is_refused(self):
        self.colours()
        self.assertEqual(self.run_check("--accept", "robot/lam")[0], 1)


class MakeTest(TwoServers):
    def make(self, *words):
        nowhere = f"http://127.0.0.1:{self.home.server_port}/nowhere"
        environment = {"PATH": os.environ["PATH"], "HOME": str(self.root), "PYTHONDONTWRITEBYTECODE": "1", "https_proxy": nowhere}
        return subprocess.run(
            ["make", "check-copies", *words], cwd=ROOT, env=environment, capture_output=True, text=True, check=False
        )

    def test_make_check_copies_without_an_address_says_what_is_missing(self):
        done = self.make()
        self.assertNotEqual(done.returncode, 0)
        self.assertIn("COPIES", done.stderr)
        self.assertEqual(list(Path(self.root).glob(".local")), [])

    def test_make_check_copies_ends_red_once_the_servers_are_silent_for_a_day(self):
        address = "COPIES=https://git.example.org/robot"
        done = self.make(address)
        self.assertEqual(done.returncode, 0, done.stderr)
        self.assertIn("unknown", done.stdout)
        path = self.root / ".local/state/walle/copies.json"
        memory = json.loads(path.read_text(encoding="utf-8"))
        for record in memory["repositories"].values():
            record["silent"] -= 24 * HOUR
        path.write_text(json.dumps(memory), encoding="utf-8")
        done = self.make(address)
        self.assertNotEqual(done.returncode, 0)
        self.assertIn("red", done.stdout)


if __name__ == "__main__":
    unittest.main()
