import json

from . import cloud
from .case import ProgramCase


class TestList(ProgramCase):
    def test_the_same_thing_becomes_one_entry_with_a_number(self):
        self.works("list", "add", "two", "milk")
        self.works("list", "add", "Milk")
        self.works("list", "add", "bread")
        self.assertEqual(["3 milk", "bread"], self.cloud.titles())

    def test_a_number_somebody_typed_on_the_phone_is_understood(self):
        self.cloud.task("phone", "2 Milch", "DESCRIPTION:without lactose")
        self.works("list", "add", "zwei Milch")
        self.assertEqual(["4 Milch"], self.cloud.titles())
        self.assertIn("DESCRIPTION:without lactose", next(iter(self.cloud.files.values())))

    def test_a_unit_is_part_of_the_entry(self):
        self.works("list", "add", "500 g flour")
        self.works("list", "add", "500g flour")
        self.works("list", "add", "flour")
        self.assertEqual(["1000 g flour", "flour"], self.cloud.titles())

    def test_a_ticked_off_entry_does_not_count(self):
        self.cloud.task("old", "milk", "STATUS:COMPLETED")
        self.works("list", "add", "milk")
        self.assertEqual(["milk", "milk"], self.cloud.titles())
        self.assertEqual(1, self.works("list", "show").count("milk"))

    def test_remove_takes_all_or_the_number_that_was_said(self):
        self.works("list", "add", "5 eggs")
        self.works("list", "remove", "2 eggs")
        self.assertEqual(["3 eggs"], self.cloud.titles())
        self.works("list", "remove", "eggs")
        self.assertEqual([], self.cloud.titles())

    def test_remove_of_something_else_fails_and_changes_nothing(self):
        self.works("list", "add", "eggs")
        self.fails("list", "remove", "milk")
        self.assertEqual(["eggs"], self.cloud.titles())
        self.works("list", "undo")
        self.assertEqual([], self.cloud.titles())

    def test_special_letters_survive(self):
        self.works("list", "add", "Käse; jung, mild \\ 48%")
        self.assertIn("Käse; jung, mild \\ 48%", self.works("list", "show"))

    def test_nonsense_is_refused_before_anything_is_sent(self):
        for entry in ("", "   ", "0 milk", "5000 milk", "x" * 81):
            with self.subTest(entry=entry):
                self.fails("list", "add", entry)
        self.assertEqual({}, self.cloud.files)


class TestUndo(ProgramCase):
    def test_undo_goes_back_step_by_step(self):
        self.works("list", "add", "two milk")
        self.works("list", "add", "milk")
        self.works("list", "undo")
        self.assertEqual(["2 milk"], self.cloud.titles())
        self.works("list", "undo")
        self.assertEqual([], self.cloud.titles())
        self.fails("list", "undo")

    def test_undo_of_a_removal_brings_back_number_and_notes(self):
        self.cloud.task("phone", "3 milk", "DESCRIPTION:without lactose")
        self.works("list", "remove", "milk")
        self.assertEqual({}, self.cloud.files)
        self.works("list", "undo")
        self.assertEqual(["3 milk"], self.cloud.titles())
        self.assertIn("DESCRIPTION:without lactose", next(iter(self.cloud.files.values())))


class TestServerAway(ProgramCase):
    def waiting(self):
        state = self.cloud.config.parent / "state" / "list.json"
        return len(json.loads(state.read_text(encoding="utf-8"))["queue"])

    def test_entries_wait_and_are_sent_once(self):
        self.works("list", "add", "bread")
        self.cloud.away = True
        self.works("list", "add", "two milk")
        self.works("list", "add", "milk")
        self.assertEqual(2, self.waiting())
        self.assertEqual(["bread"], self.cloud.titles())
        self.cloud.away = False
        self.works("list", "show")
        self.works("list", "show")
        self.assertEqual(["3 milk", "bread"], self.cloud.titles())
        self.assertEqual(0, self.waiting())

    def test_a_lost_answer_never_doubles_a_new_entry(self):
        self.cloud.lose_answer_of = "PUT"
        self.works("list", "add", "two milk")
        self.assertEqual(1, self.waiting())
        self.cloud.away = False
        self.works("list", "show")
        self.assertEqual(["2 milk"], self.cloud.titles())

    def test_a_change_on_the_phone_after_a_lost_answer_stays(self):
        self.cloud.lose_answer_of = "PUT"
        self.works("list", "add", "two milk")
        for path, data in self.cloud.files.items():
            self.cloud.files[path] = data.replace("2 milk", "5 milk")
        self.cloud.away = False
        self.works("list", "show")
        self.assertEqual(["5 milk"], self.cloud.titles())

    def test_a_lost_answer_never_doubles_a_number(self):
        self.works("list", "add", "milk")
        self.cloud.lose_answer_of = "PUT"
        self.works("list", "add", "milk")
        self.cloud.away = False
        self.works("list", "show")
        self.assertEqual(["2 milk"], self.cloud.titles())

    def test_a_lost_answer_to_a_removal_leaves_a_newer_entry_alone(self):
        self.works("list", "add", "milk")
        self.cloud.lose_answer_of = "DELETE"
        self.works("list", "remove", "milk")
        self.cloud.away = False
        self.cloud.task("phone", "milk")
        self.works("list", "show")
        self.assertEqual(["milk"], self.cloud.titles())

    def test_undo_while_away_drops_what_was_never_sent(self):
        self.cloud.away = True
        self.works("list", "add", "milk")
        self.works("list", "undo")
        self.assertEqual(0, self.waiting())
        self.cloud.away = False
        self.fails("list", "undo")
        self.assertEqual({}, self.cloud.files)

    def test_undo_after_a_lost_answer_takes_it_back(self):
        for before in ([], ["milk"]):
            with self.subTest(before=before):
                self.cloud.files.clear()
                for entry in before:
                    self.cloud.task("phone", entry)
                self.cloud.lose_answer_of = "PUT"
                self.works("list", "add", "milk")
                self.works("list", "undo")
                self.cloud.away = False
                self.works("list", "show")
                self.assertEqual(before, self.cloud.titles())

    def test_show_falls_back_to_the_last_copy(self):
        self.cloud.away = True
        self.fails("list", "show")
        self.cloud.away = False
        self.works("list", "add", "bread")
        self.works("list", "show")
        self.cloud.away = True
        self.assertIn("bread", self.works("list", "show"))

    def test_a_refused_login_keeps_the_entry_and_fails(self):
        self.cloud.refuse = {"REPORT": 401}
        self.fails("list", "add", "milk")
        self.assertEqual(1, self.waiting())
        self.cloud.refuse = {}
        self.works("list", "show")
        self.assertEqual(["milk"], self.cloud.titles())

    def test_an_entry_the_cloud_never_takes_does_not_block_the_next(self):
        self.cloud.refuse = {"PUT": 415}
        self.fails("list", "add", "milk")
        self.assertEqual(0, self.waiting())
        self.cloud.refuse = {}
        self.works("list", "add", "bread")
        self.assertEqual(["bread"], self.cloud.titles())


class TestSecrets(ProgramCase):
    def test_a_redirect_never_carries_the_password_away(self):
        self.cloud.task("phone", "milk")
        self.cloud.refuse = {"GET": 302}
        self.fails("list", "add", "milk")
        self.assertNotIn("/elsewhere", self.cloud.paths)

    def test_no_output_holds_the_password(self):
        for status in (401, 404, 500):
            self.cloud.refuse = {"REPORT": status}
            code, output, errors = self.call("list", "show")
            self.assertEqual(1, code)
            self.assertNotIn(cloud.PASSWORD, output + errors)
