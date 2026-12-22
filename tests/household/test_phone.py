import os
from unittest import mock

from daily_life.dav import Cloud

from .case import ProgramCase


class TestPhone(ProgramCase):
    def meanwhile(self, change):
        """
        Args:
            change: what the phone does between the plan and the first look at the entry.

        Returns:
            A context in which it does that once.
        """
        look, todo = Cloud.get, [change]

        def get(self, href):
            if todo:
                todo.pop()()
            return look(self, href)

        return mock.patch.object(Cloud, "get", get)

    def test_an_entry_that_became_something_else_is_left_alone(self):
        for step, after in ((("remove", "milk"), ["bread"]), (("add", "milk"), ["bread", "milk"])):
            with self.subTest(step=step):
                self.cloud.files.clear()
                self.cloud.task("phone", "milk")
                with self.meanwhile(lambda: self.cloud.task("phone", "bread")):
                    self.call("list", *step)
                self.assertEqual(after, self.cloud.titles())

    def test_an_entry_in_another_unit_is_left_alone(self):
        self.cloud.task("phone", "500 g flour")
        with self.meanwhile(lambda: self.cloud.task("phone", "2 kg flour")):
            self.fails("list", "remove", "500 g flour")
        self.assertEqual(["2 kg flour"], self.cloud.titles())

    def test_a_phone_that_drops_the_mark_doubles_nothing(self):
        self.cloud.task("phone", "milk")
        self.cloud.lose_answer_of = "PUT"
        self.works("list", "add", "milk")
        self.cloud.task("phone", "2 milk")
        self.cloud.away = False
        self.assertIn("milk", self.works("list", "show"))
        self.assertEqual(["2 milk"], self.cloud.titles())
        self.assertEqual(0, self.waiting())

    def test_undo_leaves_an_entry_of_somebody_else_alone(self):
        self.works("list", "add", "milk")
        self.cloud.files.clear()
        self.cloud.task("phone", "milk")
        self.fails("list", "undo")
        self.assertEqual(["milk"], self.cloud.titles())

    def test_what_undo_brings_back_stays_apart_from_an_entry_of_somebody_else(self):
        for removed, theirs in (("1 milk", "milk"), ("milk", "5 milk")):
            for away in (False, True):
                with self.subTest(removed=removed, away=away):
                    self.cloud.files.clear()
                    self.works("list", "add", "2 milk")
                    self.works("list", "remove", removed)
                    self.cloud.files.clear()
                    self.cloud.task("phone", theirs)
                    self.cloud.away = away
                    for _ in range(2):
                        self.works("list", "undo")
                    self.cloud.away = False
                    self.works("list", "show")
                    self.assertEqual([theirs], self.cloud.titles())

    def test_an_entry_put_back_after_a_lost_answer_is_not_removed_again(self):
        self.cloud.task("phone", "2 milk")
        self.cloud.lose_answer_of = "DELETE"
        self.works("list", "remove", "2 milk")
        self.cloud.task("phone", "5 milk")
        self.cloud.away = False
        self.assertIn("remove 2 milk", self.works("list", "show"))
        self.assertEqual(["5 milk"], self.cloud.titles())
        self.assertEqual(0, self.waiting())

    def test_an_entry_that_is_gone_after_a_lost_answer_comes_back_with_a_word(self):
        self.cloud.lose_answer_of = "PUT"
        self.works("list", "add", "milk")
        self.cloud.files.clear()
        self.cloud.away = False
        self.assertIn("add milk", self.works("list", "show"))
        self.assertEqual(["milk"], self.cloud.titles())
        self.works("list", "undo")
        self.assertEqual([], self.cloud.titles())

    def test_undo_of_something_nobody_can_tell_changes_nothing(self):
        self.cloud.task("phone", "milk")
        self.cloud.lose_answer_of = "PUT"
        self.works("list", "add", "milk")
        self.cloud.task("phone", "2 milk")
        self.cloud.away = False
        self.works("list", "show")
        self.assertIn("Look at the list", self.fails("list", "undo"))
        self.assertEqual(["2 milk"], self.cloud.titles())

    def test_undo_takes_only_what_was_added(self):
        self.cloud.task("phone", "3 milk")
        self.works("list", "add", "2 milk")
        self.cloud.task("other", "4 milk")
        self.works("list", "undo")
        self.assertEqual(["3 milk", "4 milk"], self.cloud.titles())


class TestPlace(ProgramCase):
    def test_nothing_crosses_over_to_another_list_or_account(self):
        whole = self.cloud.config.read_text(encoding="utf-8")
        self.works("list", "add", "bread")
        self.works("list", "show")
        self.cloud.away = True
        self.works("list", "add", "milk")
        others = {"list": (whole.replace('"shopping"', '"garden"'), {}), "account": (whole, {"WALLE_CLOUD_USER": "other"})}
        for name, (config, environ) in others.items():
            with self.subTest(name=name), mock.patch.dict(os.environ, environ):
                self.cloud.config.write_text(config, encoding="utf-8")
                self.cloud.away = True
                self.assertNotIn("bread", self.fails("list", "show"))
                self.assertIn("nothing", self.fails("list", "undo"))
                self.cloud.away = False
                self.assertNotIn("milk", self.works("list", "show"))
                self.assertEqual(1, len(self.cloud.files))
        self.cloud.config.write_text(whole, encoding="utf-8")
        self.works("list", "show")
        self.assertEqual(["bread", "milk"], self.cloud.titles())

    def test_an_address_with_odd_letters_blocks_nothing(self):
        for name in ("m\u00fc", "a b"):
            with self.subTest(name=name):
                self.cloud.files.clear()
                self.cloud.task(name, "milk")
                self.works("list", "remove", "milk")
                self.works("list", "add", "bread")
                self.assertEqual(["bread"], self.cloud.titles())

    def test_a_cloud_without_versions_gets_no_change_of_an_entry(self):
        self.cloud.task("phone", "milk")
        with mock.patch.object(self.cloud, "etag", lambda _data: ""):
            self.fails("list", "add", "milk")
        self.assertEqual(["milk"], self.cloud.titles())

    def test_two_accounts_with_one_address_share_nothing(self):
        whole = self.cloud.config.read_text(encoding="utf-8").replace("{user}", "robot")
        self.cloud.config.write_text(whole, encoding="utf-8")
        self.cloud.task("phone", "milk")
        self.works("list", "show")
        self.cloud.away = True
        with mock.patch.dict(os.environ, WALLE_CLOUD_USER="other"):
            self.fails("list", "show")

    def test_an_answer_that_names_another_list_changes_nothing_there(self):
        self.cloud.task("phone", "milk")
        path = next(iter(self.cloud.files))
        for other in ("garden/phone.ics", "shopping/../garden/phone.ics", "shopping/%2e%2e%2fgarden%2fphone.ics", "shopping/", "shopping"):
            with self.subTest(other=other):
                away = path.replace("shopping/phone.ics", other)
                self.cloud.files = {path: self.cloud.files[path], path.replace("shopping", "garden"): self.cloud.files[path]}
                self.cloud.lies = {path: away}
                self.fails("list", "remove", "milk")
                self.assertEqual(2, len(self.cloud.files))
