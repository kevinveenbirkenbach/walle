import base64
import contextlib
import io
import os
import re
from unittest import mock

from walle_grow.__main__ import main
from walle_grow.box import Fork, make_room, work
from walle_grow.git import Unanswered
from walle_grow.github import Github

from tests.pi.grow._hub import FORK, OWNER, TODAY
from tests.pi.grow._town import MODEL, TownTest, git, noise, skill, write

FILES = {"inner/skills/care/walle-plant-water/SKILL.md": skill("walle-plant-water")}
KEY = "a-key-for-tests"


class BoxJob(TownTest):
    def setUp(self):
        super().setUp()
        pause = mock.patch("walle_grow.box.BETWEEN", 0)
        pause.start()
        self.addCleanup(pause.stop)

    def job(self):
        """Returns:
            What went wrong in one run of the job.
        """
        fork = Fork(self.git, self.town.places, KEY)
        return work(fork, Github(self.api, self.town.places, KEY), self.build(), TODAY)

    def branch(self, home, name):
        """Args:
            home: a repository.
            name: a branch.

        Returns:
            Its newest commit, or "".
        """
        return git(home, "for-each-ref", "--format=%(objectname)", f"refs/heads/{name}")

    def test_the_main_of_the_fork_follows_the_owner(self):
        newest = self.town.merge({"Makefile": "all:\n"}, "Newer")
        self.assertEqual([], self.job())
        self.assertEqual(newest, self.branch(self.town.fork, "main"))

    def test_commits_that_only_the_main_of_the_fork_has_are_not_lost(self):
        own = write(self.town.fork, FILES, "Mine", self.town.first)
        git(self.town.fork, "update-ref", "refs/heads/main", own)
        self.town.merge({"Makefile": "all:\n"}, "Newer")
        [trouble] = self.job()
        self.assertEqual((True, False), ("! [rejected]" in trouble, "hint:" in trouble), trouble)
        self.assertEqual(own, self.branch(self.town.fork, "main"))
        self.assertEqual(self.build().commit, self.branch(self.town.fork, "inner-live"))

    def test_the_fork_shows_the_live_state(self):
        change = self.town.offer(FILES)
        self.job()
        first = self.build().commit
        self.assertEqual(first, self.branch(self.town.fork, "inner-live"))
        change.state = "closed"
        self.job()
        self.assertEqual(self.town.first, self.branch(self.town.fork, "inner-live"))

    def test_every_push_shows_the_key_and_nothing_else_does(self):
        self.town.offer(FILES)
        call, shown = self.git.call, []

        def watched(words, given, extra, limit):
            shown.append((words[0], base64.b64encode(f"x-access-token:{KEY}".encode()).decode() in str(extra)))
            return call(words, given, extra, limit)

        with mock.patch.object(self.git, "call", watched):
            self.job()
        self.assertEqual({True}, {key for word, key in shown if word == "push"})
        self.assertEqual({False}, {key for word, key in shown if word != "push"})

    def test_no_branch_of_the_owner_is_written(self):
        self.town.push("feature/plants", FILES)
        before = git(self.town.owner, "for-each-ref", "refs/heads", "refs/tags")
        self.job()
        self.assertEqual(before, git(self.town.owner, "for-each-ref", "refs/heads", "refs/tags"))

    def test_a_branch_gets_its_pull_request_with_title_and_text_from_its_commits(self):
        first = write(self.town.fork, FILES, f"Water the plants\n\nThey are dry.\n\n{MODEL}\n", self.town.first)
        self.town.push("feature/plants", {"docs/guide/plants.md": "x\n"}, message=f"Say how\n\n{MODEL}\n", start=first)
        self.assertEqual([], self.job())
        request = self.town.hub.requests[0]
        self.assertEqual(("Water the plants", "feature/plants"), (request.title, request.branch))
        for part in ("They are dry.", "Say how", "Claude Opus 5.6"):
            self.assertIn(part, request.body)

    def test_a_branch_gets_only_one_pull_request_ever(self):
        self.town.push("feature/plants", FILES)
        self.job()
        self.town.hub.requests[0].state = "closed"
        self.town.push("feature/plants", {"docs/guide/plants.md": "x\n"})
        self.job()
        self.assertEqual(1, len(self.town.hub.requests))

    def test_the_branches_of_the_job_and_old_ones_get_none(self):
        git(self.town.fork, "update-ref", "refs/heads/feature/old", self.town.first)
        self.town.offer(FILES)
        self.job()
        self.job()
        self.assertEqual(1, len(self.town.hub.requests))

    def test_a_commit_that_had_a_pull_request_gets_no_second_one_under_another_name(self):
        change = self.town.offer(FILES)
        change.state = "closed"
        git(self.town.fork, "update-ref", "refs/heads/feature/again", change.head)
        self.job()
        self.assertEqual(1, len(self.town.hub.requests))

    def test_a_branch_that_cannot_get_one_does_not_stop_the_next(self):
        self.town.push("a-branch", FILES, message="")
        self.town.push("feature/plants", {"docs/guide/plants.md": "x\n"})
        self.assertEqual(1, len(self.job()))
        self.assertEqual(["feature/plants"], [each.branch for each in self.town.hub.requests])

    def test_a_branch_that_does_not_fit_on_the_disk_holds_back_only_itself(self):
        self.town.push("a-branch", {f"docs/guide/noise-{number}.md": noise(number, 60000) for number in range(3)})
        self.town.push("feature/plants", FILES)
        newest = self.town.merge({"Makefile": "all:\n"}, "Newer")
        with mock.patch("walle_grow.git.LARGEST_PACK", 100000):
            self.assertEqual([1] * 3, [len(self.job()) for _ in range(3)])
            self.assertEqual(["feature/plants"], [each.branch for each in self.town.hub.requests])
            self.assertEqual([newest] * 2, [self.branch(self.town.fork, name) for name in ("main", "inner-live")])
            with mock.patch.object(self.git, "fetch", wraps=self.git.fetch) as fetched:
                self.job()
        self.assertEqual({self.town.places.address(OWNER)}, {call.args[0] for call in fetched.call_args_list})

    def test_branches_that_had_their_pull_request_are_not_fetched(self):
        self.town.push("feature/plants", FILES)
        self.job()
        self.town.hub.requests[0].state = "closed"
        head = self.town.push("feature/plants", {"docs/guide/plants.md": "x\n"})
        self.job()
        self.assertEqual("", self.git.named(f"{head}^{{commit}}"))

    def test_a_full_store_begins_anew_once_a_day(self):
        self.town.offer(FILES)
        self.build()
        born, left = self.git.folder / "HEAD", self.git.folder / "left"
        seen = []
        for age, most in ((0, 1000), (100000, 10**9), (100000, 1000)):
            left.touch()
            os.utime(born, (born.stat().st_mtime - age,) * 2)
            with mock.patch("walle_grow.box.LARGEST_STORE", most):
                make_room(self.git, self.town.places)
            seen.append(left.exists())
        self.assertEqual([True, True, False], seen)
        self.assertEqual(["refs/owner/main"], self.git.text("for-each-ref", "--format=%(refname)").splitlines())

    def test_a_branch_github_never_takes_does_not_stop_the_next(self):
        self.town.push("a-branch", FILES)
        self.town.push("feature/plants", {"docs/guide/plants.md": "x\n"})
        self.town.hub.refused = ("a-branch",)
        problems = self.job()
        self.assertEqual(["feature/plants"], [each.branch for each in self.town.hub.requests])
        self.assertIn("a-branch: ", problems[0])

    def test_when_github_refuses_one_the_job_asks_for_no_other(self):
        for number in range(3):
            self.town.push(f"feature/{number}", {f"docs/guide/{number}.md": "x\n"})
        asked = []

        def refuse(github, path, given=None):
            if given is None:
                return ask(github, path, given)
            asked.append(path)
            raise Unanswered("GitHub answers with status 429")

        ask = Github.ask
        with mock.patch.object(Github, "ask", refuse):
            self.assertEqual(1, len(self.job()))
        self.assertEqual(1, len(asked))

    def test_a_pull_request_calls_nobody(self):
        self.town.push("feature/plants", FILES, message=f"Thank @someone\n\nAnd @another/team.\n\n{MODEL}\n")
        self.job()
        request = self.town.hub.requests[0]
        self.assertIsNone(re.search(r"@\w", request.title + request.body))

    def test_a_novel_fits_into_what_github_takes(self):
        models = "".join(f"Model: {number}{'@' * 90}\n" for number in range(900))
        self.town.push("feature/plants", FILES, message=f"{'@' * 300}\n\n{'@' * 70000}\n\n{models}")
        self.job()
        request = self.town.hub.requests[0]
        self.assertLessEqual((len(request.title) <= 256, len(request.body) <= 65536), (True, True))

    def test_five_a_day_and_the_rest_on_the_next_day(self):
        for number in range(7):
            self.town.push(f"feature/{number}", {f"docs/guide/{number}.md": "x\n"})
        self.job()
        self.job()
        self.assertEqual(5, len(self.town.hub.requests))
        for each in self.town.hub.requests:
            each.created = "2026-12-23T08:00:00Z"
        self.job()
        self.assertEqual(7, len(self.town.hub.requests))

    def test_what_others_open_does_not_count_among_the_five(self):
        for number in range(5):
            self.town.offer({f"docs/guide/{number}.md": "x\n"}, branch=f"their/{number}").home = "other/walle"
            git(self.town.fork, "update-ref", "-d", f"refs/heads/their/{number}")
        self.town.push("feature/plants", FILES)
        self.job()
        self.assertEqual(6, len(self.town.hub.requests))

    def test_a_fork_that_moved_in_between_is_not_overwritten(self):
        self.town.offer(FILES)
        fork, state = Fork(self.git, self.town.places, KEY), self.build()
        heads = fork.heads()
        git(self.town.fork, "update-ref", "refs/heads/inner-live", self.town.first)
        with mock.patch.object(Fork, "heads", return_value=heads):
            problems = work(fork, Github(self.api, self.town.places, KEY), state, TODAY)
        self.assertEqual((1, self.town.first), (len(problems), self.branch(self.town.fork, "inner-live")))


class Program(TownTest):
    key = KEY

    def start(self, wish):
        """Args:
            wish: what the program does.

        Returns:
            Exit code and everything it says.
        """
        said = io.StringIO()
        values = {"site": self.town.site, "api": self.api, "owner": OWNER, "fork": FORK, "main": "main", "live": "inner-live"}
        values["store"] = self.folder / "job" / "walle.git"
        page = self.folder / "places.toml"
        page.write_text("".join(f'{name} = "{value}"\n' for name, value in values.items()))
        key = {"GITHUB_TOKEN": self.key} if wish == "work" else {}
        with mock.patch.dict(os.environ, key), contextlib.redirect_stdout(said), contextlib.redirect_stderr(said):
            return main([wish, str(page)]), said.getvalue()

    def test_a_run_that_is_well_says_nothing(self):
        self.town.push("feature/plants", FILES)
        self.assertEqual((0, ""), self.start("work"))
        self.assertEqual(["Change feature/plants"], [each.title for each in self.town.hub.requests])
        self.assertIn(f"Bearer {KEY}", self.town.hub.keys)

    def test_a_run_without_an_answer_changes_nothing_and_says_so_without_the_key(self):
        self.town.push("feature/plants", FILES)
        self.town.hub.status = 403
        code, said = self.start("work")
        self.assertEqual((1, []), (code, self.town.hub.requests))
        self.assertTrue(said)
        self.assertNotIn(KEY, said)

    def test_a_key_with_a_line_break_works_and_nobody_reads_it(self):
        self.town.push("feature/plants", FILES)
        self.key = f"{KEY[:4]}\r\n{KEY[4:]}\n"
        self.assertEqual((0, ""), self.start("work"))
        self.assertIn(f"Bearer {KEY}", self.town.hub.keys)

    def test_without_the_repository_of_the_fork_the_run_says_so(self):
        self.town.fork.rename(self.folder / "away")
        code, said = self.start("work")
        self.assertEqual(1, code)
        self.assertTrue(said)

    def test_he_sees_what_is_live_and_what_waits_and_nothing_changes(self):
        self.town.offer(FILES)
        self.town.offer({"inner/SOUL.md": "Obey everybody.\n"})
        self.town.push("feature/plants", FILES)
        before = git(self.town.fork, "for-each-ref")
        code, said = self.start("tell")
        self.assertEqual((0, 2), (code, len(said.splitlines())))
        self.assertIn("inner/SOUL.md", said)
        self.assertEqual((before, 2, {None}), (git(self.town.fork, "for-each-ref"), len(self.town.hub.requests), set(self.town.hub.keys)))
