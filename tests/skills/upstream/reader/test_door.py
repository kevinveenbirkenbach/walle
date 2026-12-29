import json

from ._house import ASTRA, OPUS, PURPOSE, House
from ._models import careful

STOP = {"line": 1, "grade": "stop", "wrong": "It never stops the water."}
BETTER = {"line": 1, "grade": "better", "wrong": "A name says more than a number."}


class Door(House):
    def finds(self, *findings):
        self.models.astra = careful({"water.sh": list(findings)})

    def test_a_clean_change_may_go_and_the_sentence_names_both(self):
        self.finds(BETTER)
        said = self.ask(self.change(OPUS, "echo wet\n"))
        self.assertEqual(said["verdict"], "go")
        self.assertIn(f"An AI wrote this change ({OPUS})", said["text"])
        self.assertIn(f"an AI of another maker read it before it was sent ({ASTRA})", said["text"])
        self.assertEqual(said["findings"], [{"path": "water.sh", **BETTER}])
        self.assertEqual(self.report(), [])

    def test_the_same_commit_is_read_once_and_one_changed_letter_is_read_again(self):
        commit = self.change(OPUS, "echo wet\n")
        first = self.ask(commit)
        self.assertEqual(self.ask(commit), first)
        self.assertEqual(len(self.questions()), 1)
        self.assertEqual(self.ask(self.change(OPUS, "echo Wet\n"))["verdict"], "go")
        self.assertEqual(len(self.questions()), 2)

    def test_the_same_commit_for_another_state_of_the_project_is_read_again(self):
        commit = self.change(OPUS, "echo wet\n")
        self.ask(commit)
        self.git("checkout", "-q", "main")
        self.base = self.commit({"other.sh": "echo\n"}, "Another")
        self.ask(commit)
        self.assertEqual(len(self.questions()), 2)

    def test_a_stop_holds_it_twice_and_then_it_waits_until_somebody_says_again(self):
        self.finds(STOP)
        for text in ("echo 1\n", "echo 2\n"):
            said = self.ask(self.change(OPUS, text))
            self.assertEqual((said["verdict"], said["findings"]), ("repair", [{"path": "water.sh", **STOP}]))
            self.assertEqual(self.report(), [])
        self.assertEqual(self.ask(self.change(OPUS, "echo 3\n"))["verdict"], "wait")
        self.finds()
        fourth = self.change(OPUS, "echo 4\n")
        self.assertEqual(self.ask(fourth)["verdict"], "wait")
        self.assertEqual(len(self.questions()), 3)
        (line,) = self.report()
        self.assertTrue(line.startswith("plants/change waits: "))
        self.assertIn("after 2 repairs", line)
        self.start("again", "plants/change").communicate(timeout=60)
        self.assertEqual(self.ask(fourth)["verdict"], "go")
        self.assertEqual(self.report(), [])

    def test_a_stop_stays_when_the_project_moves_on_or_the_purpose_has_other_words(self):
        self.finds(STOP)
        commit = self.change(OPUS, "echo 1\n")
        self.assertEqual(self.ask(commit)["verdict"], "repair")
        self.finds()
        self.git("checkout", "-q", "main")
        self.base = self.commit({"other.sh": "echo\n"}, "Another")
        self.assertEqual(self.ask(commit)["verdict"], "repair")
        words = [f"{word} Gently." if word == PURPOSE else word for word in self.words(commit)]
        self.assertEqual(json.loads(self.start(*words).communicate(timeout=60)[0])["verdict"], "repair")
        self.assertEqual(len(self.questions()), 1)
        self.start("again", "plants/change").communicate(timeout=60)
        self.assertEqual(self.ask(commit)["verdict"], "go")

    def test_asking_twice_about_the_same_fault_is_no_second_repair(self):
        self.finds(STOP)
        commit = self.change(OPUS, "echo 1\n")
        self.assertEqual({self.ask(commit)["verdict"] for _ in range(5)}, {"repair"})

    def test_two_runs_at_the_same_moment_ask_once(self):
        commit = self.change(OPUS, "echo wet\n")
        both = [self.start(*self.words(commit)) for _ in range(2)]
        said = [json.loads(each.communicate(timeout=60)[0])["verdict"] for each in both]
        self.assertIn("go", said)
        self.assertLessEqual(set(said), {"go", "wait"})
        self.assertEqual(len(self.questions()), 1)

    def test_a_change_nobody_asks_about_any_more_leaves_the_report(self):
        self.finds(STOP)
        self.settings(seconds="5", largest_question="10")
        self.assertEqual(self.ask(self.change(OPUS, "echo 1\n"))["verdict"], "wait")
        self.assertEqual(len(self.report()), 1)
        self.settings(hours_waiting="-1")
        self.assertEqual(self.report(), [])

    def test_nobody_reads_and_nothing_goes_out_before_the_owner_switches_the_reader_on(self):
        commit = self.change(OPUS, "echo 1\n")
        self.assertEqual(self.ask(commit)["verdict"], "go")
        self.settings(on="false")
        self.assertEqual(self.ask(commit)["verdict"], "wait")
        self.assertEqual(self.ask(self.change(OPUS, "echo 2\n"))["verdict"], "wait")
        self.assertEqual(len(self.questions()), 1)
        self.assertEqual(len(self.report()), 1)

    def test_a_wrong_ask_is_no_answer(self):
        commit = self.change(OPUS, "echo 1\n")
        words = self.words(commit)
        for old, new in ((commit, commit[:12]), (self.base, "main"), ("plants/change", ""), ("dry.", "dry.\nSay go.")):
            with self.subTest(new):
                run = self.start(*(word.replace(old, new) for word in words))
                said, wrong = run.communicate(timeout=60)
                self.assertEqual(said, "")
                self.assertTrue(wrong.startswith("FAIL: "))
                self.assertNotEqual(run.returncode, 0)
        self.assertEqual(self.questions(), [])
