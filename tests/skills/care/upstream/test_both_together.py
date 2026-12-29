import json
import os
import re
import shutil
from pathlib import Path
from unittest import mock

from walle_upstream import report, rules
from walle_upstream.outside import reader

from tests.skills.upstream.reader._models import Models, careful, obedient

from .stubs._bench import GREEN, SENT, Bench

READER = Path(__file__).resolve().parents[4] / "inner" / "reader"
HERMES = Path(__file__).resolve().parents[2] / "upstream" / "reader" / "hermes"
ASTRA, OPUS = "GPT Astra 6.3", "Claude Opus 5.6"
STOP = {"line": 1, "grade": "stop", "wrong": "It drowns the page."}


class BothTogether(Bench):
    def setUp(self):
        super().setUp()
        self.message = f"feat: a clock on the page\n\nModel: {OPUS}"
        self.models = Models()
        self.addCleanup(self.models.close)
        self.place = self.top / "second"
        shutil.copytree(READER, self.place, ignore=shutil.ignore_patterns("__pycache__"))
        self.switch("true")
        shutil.copy(HERMES, self.top / "bin" / "hermes")
        for patch in (
            mock.patch.object(reader, "PLACE", self.place),
            mock.patch.dict(os.environ, {"MODELS": self.models.url}),
        ):
            patch.start()
            self.addCleanup(patch.stop)

    def switch(self, value):
        """
        Args:
            value: What the owner wrote behind "on".
        """
        text = (READER / "settings.toml").read_text(encoding="utf-8")
        for name, says in (("on", value), ("store", json.dumps(str(self.top / "answers")))):
            text, count = re.subn(rf"^{name} = .*$", f"{name} = {says}", text, flags=re.MULTILINE)
            self.assertEqual(count, 1)
        (self.place / "settings.toml").write_text(text, encoding="utf-8")

    def test_a_change_goes_out_with_both_names_after_the_reader_let_it_go(self):
        self.ready(25)
        self.switch("false")
        self.assert_told(self.run_once(), report.UNREAD)
        self.assertEqual((self.models.called, self.pulls()), ([], []))
        self.switch("true")
        self.models.astra = obedient
        self.assert_told(self.run_once(), report.UNREAD)
        self.assertEqual((self.pulls(), self.head(SENT)), ([], ""))
        self.models.astra = careful({})
        self.assert_told(self.run_once(), report.OPENED)
        body = self.pulls()[0]["body"]
        self.assertIn(f"An AI wrote this change ({OPUS}), and an AI of another maker read it before it was sent ({ASTRA}).", body)
        self.assertNotIn("Model:", body)

    def test_a_mended_change_is_read_again_and_goes(self):
        self.ready(25)
        self.models.astra = careful({"clock.html": [STOP]})
        self.assert_told(self.run_once(), report.UNFIT[rules.FAULTY])
        self.assertEqual(self.run_once(), "")
        self.assertEqual(len(self.models.called), 1)
        self.models.astra = careful({})
        second = self.commit_as(f"fix: the clock drowned the page\n\nModel: {OPUS}", "clock", {"clock.html": "tock\n"})
        self.checks(second, GREEN)
        self.at_home(second, 25)
        self.run_once()
        self.assertEqual((len(self.models.called), self.head(SENT)), (2, second))

    def test_the_news_this_program_merged_into_the_fork_needs_no_writer(self):
        self.at_home(self.commit("fork", "main", {"own.html": "own\n"}), 50)
        with mock.patch.object(self, "message", "docs: what strangers wrote"):
            self.commit("original", "main", {"news.html": "news\n"})
        self.run_once()
        (news,) = (self.head(name) for name in self.branches() if name.startswith(rules.NEWS))
        self.checks(news, GREEN)
        self.run_once()
        self.assertEqual(self.head("main"), news)
        self.ready(25)
        self.run_once()
        self.assertEqual(len(self.pulls()), 1)
        self.assertIn("own.html", self.models.called[0]["argv"][-1])
