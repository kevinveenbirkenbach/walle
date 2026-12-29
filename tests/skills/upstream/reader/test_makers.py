from ._house import ASTRA, OPUS, House

ROW = """
[[model]]
name = "{name}"
maker = "{maker}"
way = "gateway"
call = "{name}"
answers = "{name}"
quota = "{quota}"
"""


class Makers(House):
    def add(self, **row):
        with (self.tables / "models.toml").open("a", encoding="utf-8") as file:
            file.write(ROW.format(**row))

    def test_each_is_read_by_the_other(self):
        self.assertEqual(self.ask(self.change(OPUS, "echo 1\n"))["verdict"], "go")
        self.assertEqual((len(self.models.called), len(self.models.sent)), (1, 0))
        self.assertEqual(self.ask(self.git_from_main(ASTRA))["verdict"], "go")
        self.assertEqual((len(self.models.called), len(self.models.sent)), (1, 1))

    def git_from_main(self, writer):
        self.git("checkout", "-q", "-b", "other", self.base)
        return self.change(writer, "echo other\n")

    def test_a_yes_that_is_kept_counts_only_as_long_as_its_reader_may_read(self):
        commit = self.change(OPUS, "echo 1\n")
        self.assertEqual((self.ask(commit)["verdict"], self.ask(commit)["verdict"]), ("go", "go"))
        self.assertEqual(len(self.models.called), 1)
        self.table("models.toml", {"maker": '"The same"'})
        self.assertEqual(self.ask(commit)["verdict"], "wait")
        self.table("models.toml", {})
        self.assertEqual(self.ask(commit)["verdict"], "go")
        self.assertEqual(len(self.models.called), 1)

    def test_nobody_of_the_same_maker_is_asked_when_the_others_are_out_of_quota(self):
        self.add(name="gpt-small", maker="OpenAI", quota="the subscription of the owner")
        self.models.code = 429
        said = self.ask(self.change(ASTRA, "echo 1\n"))
        self.assertEqual(said["verdict"], "wait")
        self.assertEqual(self.models.called, [])
        self.assertEqual([each["body"]["model"] for each in self.models.sent], [self.call(OPUS)])
        self.assertEqual(len(self.report()), 1)

    def test_a_change_of_two_makers_finds_no_reader(self):
        self.change(OPUS, "echo 1\n")
        self.assertEqual(self.ask(self.change(ASTRA, "echo 2\n"))["verdict"], "wait")
        self.assertEqual(self.questions(), [])

    def test_a_writer_nobody_knows_and_a_commit_without_one_are_not_read(self):
        for message in ("Water\n\nModel: Mystery 1", "Water"):
            with self.subTest(message):
                self.git("reset", "-q", "--hard", self.base)
                self.assertEqual(self.ask(self.commit({"water.sh": message}, message))["verdict"], "wait")
        self.assertEqual(self.questions(), [])

    def test_a_merge_that_adds_words_of_its_own_needs_a_writer(self):
        first = self.change(OPUS, "echo 1\n")
        self.git("checkout", "-q", "-b", "side", self.base)
        self.commit({"side.sh": "echo side\n"}, f"Side\n\nModel: {OPUS}")
        self.git("merge", "-q", "--no-commit", first)
        self.assertEqual(self.ask(self.commit({}, "Both"))["verdict"], "go")
        self.git("reset", "-q", "--hard", "HEAD^")
        self.git("merge", "-q", "--no-commit", first)
        self.assertEqual(self.ask(self.commit({"side.sh": "echo more\n"}, "Both"))["verdict"], "wait")
        self.assertEqual(len(self.questions()), 1)

    def test_a_model_without_a_paid_quota_stops_the_reader(self):
        self.add(name="other", maker="Another", quota="")
        run = self.start(*self.words(self.change(OPUS, "echo 1\n")))
        said, wrong = run.communicate(timeout=60)
        self.assertEqual((said, run.returncode), ("", 1))
        self.assertIn("quota", wrong)
        self.assertEqual(self.questions(), [])

    def test_the_questions_of_a_day_have_an_end(self):
        self.settings(most_a_day="2")
        said = [self.ask(self.change(OPUS, f"echo {number}\n"))["verdict"] for number in range(3)]
        self.assertEqual(said, ["go", "go", "wait"])
        self.assertEqual(len(self.questions()), 2)
