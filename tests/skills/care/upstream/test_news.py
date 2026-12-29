import subprocess
import sys

from walle_upstream import report
from walle_upstream.outside.clone import Clone
from walle_upstream.outside.github import Facts
from walle_upstream.outside.shell import Refused

from .stubs._bench import FORK, GREEN, ORIGINAL, RED, RUNNING, SKILL, Bench

NEWS = "upstream-news/"


class News(Bench):
    def setUp(self):
        super().setUp()
        self.at_home(self.head("main"), 100)

    def news(self):
        return [branch for branch in self.branches() if branch.startswith(NEWS)]

    def test_news_arrives_once_its_checks_are_green(self):
        theirs = self.commit("original", "main", {"news.md": "news\n"})
        before = self.head("main")
        self.assertEqual(self.run_once(), "")
        self.assertEqual((self.head("main"), len(self.news()), len(self.pulls_at(FORK))), (before, 1, 1))
        self.checks(theirs, RUNNING)
        self.assertEqual(self.run_once(), "")
        self.assertEqual(self.head("main"), before)
        self.checks(theirs, GREEN)
        self.assert_told(self.run_once(), report.NEWS_IN)
        self.assertEqual((self.head("main"), self.news()), (theirs, []))
        self.assertEqual(self.run_once(), "")

    def test_news_nobody_checks_is_a_task(self):
        self.commit("original", "main", {"news.md": "news\n"})
        self.assertEqual(self.run_once(), "")
        self.assert_told(self.run_once(), report.NEWS_UNCHECKED)
        self.assertEqual(self.run_once(), "")

    def test_a_push_without_a_connection_is_not_told_as_done(self):
        theirs = self.commit("original", "main", {"news.md": "news\n"})
        self.run_once()
        self.checks(theirs, GREEN)
        self.offline("push")
        text = self.run_once()
        self.assert_told(text, report.CUT_OFF)
        self.assert_not_told(text, report.NEWS_IN)
        self.online()
        self.assert_told(self.run_once(), report.NEWS_IN)
        self.assertEqual(self.head("main"), theirs)

    def test_a_dry_run_never_moves_the_main_branch(self):
        self.checks(self.commit("original", "main", {"news.md": "news\n"}), GREEN)
        self.run_once()
        before = self.head("main")
        self.assert_told(self.dry_run(), report.NEWS_IN)
        self.assertEqual(self.head("main"), before)

    def test_the_guard_of_every_clone_lets_public_news_through(self):
        guard = SKILL.parents[2] / "home" / "walle-name-protect" / "scripts" / "private_words.py"
        words, clones = self.folder / "words.txt", self.top / "none"
        clones.mkdir()
        subprocess.run([sys.executable, guard, "--words", words, "install", clones], check=True, capture_output=True)
        theirs = self.commit("original", "main", {"news.md": "by Rumpelstilz\n"})
        self.checks(theirs, GREEN)
        self.run_once()
        self.run_once()
        self.assertEqual(self.head("main"), theirs)

    def test_a_commit_that_is_on_no_branch_never_leaves_as_news(self):
        self.commit("original", "main", {"news.md": "news\n"})
        self.run_once()
        place = self.top / "github" / FORK
        clone = Clone(self.folder / "clones", FORK, Facts("wallededomo", ORIGINAL, "main", "main"))
        hidden = self.commit("fork", "hidden", {"diary.md": "secret\n"})
        joined = self.commit("fork", "hidden", {"more.md": "more\n"})
        self.git(place, "update-ref", "-d", "refs/heads/hidden")
        self.git(clone.folder, "fetch", "--quiet", str(self.top / "desk" / FORK), joined)
        for commit, may_go in ((joined, False), (hidden, True)):
            with self.subTest(commit=commit):
                if may_go:
                    clone.push(commit, f"{NEWS}test")
                    self.assertEqual(self.head(f"{NEWS}test"), hidden)
                else:
                    self.assertRaises(Refused, clone.push, commit, f"{NEWS}test")
                    self.assertEqual(self.head(f"{NEWS}test"), "")

    def test_news_beside_commits_of_the_fork(self):
        ours = self.commit("fork", "main", {"ours.md": "ours\n"})
        theirs = self.commit("original", "main", {"theirs.md": "theirs\n"})
        self.run_once()
        candidate = self.head(self.news()[0])
        self.checks(candidate, GREEN)
        self.run_once()
        self.assertEqual(self.head("main"), candidate)
        parents = self.git(self.top / "github" / FORK, "log", "-1", "--format=%P", "main")
        self.assertEqual(parents, f"{ours} {theirs}")

    def test_red_news_stays_outside_and_is_told_once(self):
        theirs = self.commit("original", "main", {"news.md": "news\n"})
        before = self.head("main")
        self.run_once()
        self.checks(theirs, RED)
        self.assert_told(self.run_once(), report.NEWS_RED)
        self.assertEqual(self.run_once(), "")
        self.assertEqual(self.head("main"), before)

    def test_newer_news_takes_the_place_of_red_news(self):
        self.checks(self.commit("original", "main", {"news.md": "bad\n"}), RED)
        self.run_once()
        repaired = self.commit("original", "main", {"news.md": "good\n"})
        self.checks(repaired, GREEN)
        self.run_once()
        self.run_once()
        self.assertEqual((self.head("main"), self.news()), (repaired, []))

    def test_news_the_main_branch_has_moved_past_is_made_anew(self):
        for rows in (GREEN, RED, RUNNING, []):
            with self.subTest(rows=rows):
                self.setUp()
                theirs = self.commit("original", "main", {"news.md": "news\n"})
                self.run_once()
                [old] = self.news()
                self.checks(theirs, rows)
                ours = self.commit("fork", "main", {"ours.md": "ours\n"})
                self.assert_not_told(self.run_once(), report.REFUSED)
                [new] = self.news()
                self.assertNotEqual(new, old)
                self.checks(self.head(new), GREEN)
                self.run_once()
                self.assertEqual((self.git(self.top / "github" / FORK, "log", "-1", "--format=%P", "main")), f"{ours} {theirs}")

    def test_a_repair_outlives_a_main_branch_that_moves_on(self):
        self.checks(self.commit("original", "main", {"news.md": "bad\n"}), RED)
        self.run_once()
        repair = self.commit("fork", self.news()[0], {"repair.md": "good\n"})
        self.checks(repair, GREEN)
        self.commit("fork", "main", {"ours.md": "ours\n"})
        self.run_once()
        self.commit("original", "main", {"more.md": "more\n"})
        self.run_once()
        [branch] = self.news()
        self.checks(self.head(branch), GREEN)
        self.run_once()
        self.assertEqual(self.git(self.top / "github" / FORK, "show", "main:repair.md"), "good")

    def test_a_refused_step_names_the_reason(self):
        self.commit("original", "main", {"news.md": "news\n"})
        for answer, reason in (
            ("error: GH013: rule violations found\nReview all rules\n", "GH013: rule violations found"),
            ("Hello from the server\nfatal: the disk is full\n", "the disk is full"),
        ):
            with self.subTest(reason=reason):
                self.refuse("refs/heads/", answer)
                text = self.run_once()
                self.assert_told(text, report.REFUSED)
                self.assertIn(reason, text)
                self.assertNotIn("To https", text)

    def test_a_repair_of_walle_on_the_news_is_kept(self):
        self.checks(self.commit("original", "main", {"news.md": "bad\n"}), RED)
        self.run_once()
        [branch] = self.news()
        repair = self.commit("fork", branch, {"repair.md": "good\n"})
        self.commit("original", "main", {"more.md": "more\n"})
        self.run_once()
        self.assertEqual(self.head(branch), repair)
        self.checks(repair, GREEN)
        self.run_once()
        self.assertEqual(self.head("main"), repair)

    def test_refused_news_does_not_hold_the_changes_back(self):
        self.ready(25)
        self.commit("original", "main", {"news.md": "news\n"})
        self.refuse(NEWS, "no workflow right\n")
        text = self.run_once()
        self.assert_told(text, report.REFUSED)
        self.assert_told(text, report.OPENED)

    def test_a_conflict_is_one_task(self):
        before = self.commit("fork", "main", {"README.md": "ours\n"})
        self.commit("original", "main", {"README.md": "theirs\n"})
        text = self.run_once()
        self.assert_told(text, report.CONFLICT)
        self.assertIn(f"{FORK}/compare/main...infinito-nexus:main", text)
        self.assertEqual(self.run_once(), "")
        self.commit("original", "main", {"README.md": "theirs again\n"})
        self.assertEqual(self.run_once(), "")
        self.assertEqual((self.head("main"), self.news()), (before, []))

    def test_a_second_conflict_after_the_first_is_solved(self):
        self.commit("fork", "main", {"README.md": "ours\n"})
        self.commit("original", "main", {"README.md": "theirs\n"})
        self.run_once()
        desk = self.top / "desk" / FORK
        self.git(desk, "fetch", "--quiet", "--all")
        self.git(desk, "checkout", "--quiet", "--detach", "fork/main")
        self.git(desk, "merge", "--quiet", "--no-edit", "-s", "ours", "original/main")
        self.git(desk, "push", "--quiet", "fork", "HEAD:refs/heads/main")
        self.assertEqual(self.run_once(), "")
        self.commit("original", "main", {"README.md": "theirs once more\n"})
        self.assert_told(self.run_once(), report.CONFLICT)

    def test_a_main_branch_that_was_renamed_at_the_original(self):
        place = self.top / "github" / ORIGINAL
        self.git(place, "branch", "--move", "main", "trunk")
        self.git(place, "symbolic-ref", "HEAD", "refs/heads/trunk")
        repos = self.store()["repos"]
        repos[ORIGINAL]["main"] = "trunk"
        self.store(repos=repos)
        self.git(self.top / "desk" / FORK, "fetch", "--quiet", "--prune", "original")
        theirs = self.commit_on("original/trunk", "original", "trunk", {"news.md": "news\n"})
        self.checks(theirs, GREEN)
        self.ready(25)
        self.run_once()
        self.assertEqual(self.pulls()[0]["base"], "trunk")
        self.run_once()
        self.assertEqual(self.head("main"), theirs)
