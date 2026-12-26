from unittest import mock

from daily_life.config import Account
from daily_life.dav import Cloud, Unreadable

from ._case import ProgramCase
from .stubs import _cloud as cloud


def taking(name):
    """
    Args:
        name: the only thing the cloud takes.

    Returns:
        Cloud.create of a cloud that refuses the text of everything else.
    """
    create = Cloud.create

    def picky(self, href, data):
        if name not in data:
            raise Unreadable(415, "refused")
        return create(self, href, data)

    return picky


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

    def test_a_private_entry_stays_quiet_and_untouched(self):
        self.cloud.task("own", "medicine", "CLASS:PRIVATE")
        self.assertNotIn("medicine", self.works("list", "show"))
        self.fails("list", "remove", "medicine")
        self.assertEqual(["medicine"], self.cloud.titles())

    def test_remove_takes_all_or_the_number_that_was_said(self):
        self.works("list", "add", "5 eggs")
        self.works("list", "remove", "2 eggs")
        self.assertEqual(["3 eggs"], self.cloud.titles())
        self.works("list", "remove", "eggs")
        self.assertEqual([], self.cloud.titles())

    def test_remove_without_a_number_takes_the_thing_in_every_unit(self):
        self.works("list", "add", "500 g flour")
        self.works("list", "add", "two flour")
        self.works("list", "remove", "flour")
        self.assertEqual([], self.cloud.titles())
        self.works("list", "undo")
        self.assertEqual(["2 flour", "500 g flour"], self.cloud.titles())

    def test_a_large_sum_is_still_the_same_entry(self):
        for _ in range(3):
            self.works("list", "add", "500 g flour")
        self.assertEqual(["1500 g flour"], self.cloud.titles())
        self.works("list", "undo")
        self.assertEqual(["1000 g flour"], self.cloud.titles())
        self.works("list", "remove", "1000 g flour")
        self.assertEqual([], self.cloud.titles())

    def test_a_name_that_starts_with_a_number_stays_one_entry(self):
        for _ in range(2):
            self.works("list", "add", "a six pack of beer")
        self.assertEqual(1, len(self.cloud.titles()))
        self.works("list", "undo")
        self.works("list", "remove", "a six pack of beer")
        self.assertEqual([], self.cloud.titles())

    def test_a_number_is_taken_from_all_entries_of_the_thing(self):
        self.cloud.task("one", "milk")
        self.cloud.task("two", "3 milk")
        self.assertIn("5", self.works("list", "add", "milk"))
        self.works("list", "undo")
        self.works("list", "remove", "2 milk")
        self.assertEqual(["2 milk"], self.cloud.titles())
        self.works("list", "undo")
        self.assertEqual(4, sum(int(title.split()[0]) if " " in title else 1 for title in self.cloud.titles()))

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

    def test_undo_finds_an_entry_that_an_earlier_undo_brought_back(self):
        for away in (False, True):
            with self.subTest(away=away):
                for entry in ("2 milk", "3 milk"):
                    self.works("list", "add", entry)
                self.works("list", "remove", "milk")
                self.cloud.away = away
                for _ in range(2):
                    self.works("list", "undo")
                self.cloud.away = False
                self.works("list", "show")
                self.assertEqual(["2 milk"], self.cloud.titles())
                self.works("list", "undo")
                self.assertEqual([], self.cloud.titles())

    def test_undo_of_a_removal_brings_back_number_and_notes(self):
        self.cloud.task("phone", "3 milk", "DESCRIPTION:without lactose")
        self.works("list", "remove", "milk")
        self.assertEqual({}, self.cloud.files)
        self.works("list", "undo")
        self.assertEqual(["3 milk"], self.cloud.titles())
        self.assertIn("DESCRIPTION:without lactose", next(iter(self.cloud.files.values())))


class TestServerAway(ProgramCase):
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

    def add_milk_and_lose_the_answer(self, before):
        self.cloud.files.clear()
        for entry in before:
            self.cloud.task("phone", entry)
        self.cloud.lose_answer_of = "PUT"
        self.works("list", "add", "milk")

    def test_what_was_bought_after_a_lost_answer_does_not_come_back(self):
        for before in ([], ["milk"]):
            with self.subTest(before=before):
                self.add_milk_and_lose_the_answer(before)
                for path, data in self.cloud.files.items():
                    self.cloud.files[path] = data.replace("STATUS:NEEDS-ACTION\r\n", "").replace("END:VTODO", "STATUS:COMPLETED\r\nEND:VTODO")
                self.cloud.away = False
                self.assertNotIn("milk", self.works("list", "show"))

    def test_a_lost_answer_never_doubles_a_number(self):
        self.works("list", "add", "milk")
        self.cloud.lose_answer_of = "PUT"
        self.works("list", "add", "milk")
        self.cloud.away = False
        self.works("list", "show")
        self.assertEqual(["2 milk"], self.cloud.titles())

    def test_an_answer_that_was_only_late_overwrites_nothing(self):
        self.cloud.task("late", "5 milk")
        href = next(iter(self.cloud.files))
        account = Account(self.cloud.url, cloud.USER, cloud.PASSWORD)
        Cloud(account, "/").create(href, "BEGIN:VCALENDAR")
        self.assertEqual(["5 milk"], self.cloud.titles())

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
                self.add_milk_and_lose_the_answer(before)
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

    def test_a_cloud_that_refuses_everything_costs_no_entry(self):
        self.cloud.away = True
        for entry in ("candles", "napkins"):
            self.works("list", "add", entry)
        self.cloud.away = False
        self.cloud.refuse = {method: 400 for method in ("REPORT", "GET", "PUT", "DELETE")}
        self.fails("list", "add", "rice")
        self.assertEqual(3, self.waiting())
        self.cloud.refuse = {}
        self.works("list", "show")
        self.assertEqual(["candles", "napkins", "rice"], self.cloud.titles())

    def test_a_refusal_after_a_lost_answer_costs_no_entry(self):
        self.cloud.lose_answer_of = "PUT"
        self.works("list", "add", "milk")
        self.cloud.files.clear()
        self.cloud.away = False
        self.cloud.refuse = {method: 400 for method in ("REPORT", "GET", "PUT", "DELETE")}
        self.fails("list", "show")
        self.assertEqual(1, self.waiting())

    def test_an_entry_that_arrived_before_the_cloud_refuses_can_still_be_taken_back(self):
        self.cloud.lose_answer_of = "PUT"
        self.works("list", "add", "milk")
        self.cloud.away = False
        self.cloud.refuse = {"PUT": 415}
        self.works("list", "undo")
        self.assertEqual([], self.cloud.titles())
        self.assertEqual(0, self.waiting())

    def test_what_the_cloud_does_not_take_waits_until_it_does(self):
        for status in (400, 415):
            with self.subTest(status=status):
                self.cloud.files.clear()
                self.cloud.away = True
                for entry in ("candles", "napkins"):
                    self.works("list", "add", entry)
                self.cloud.away = False
                self.cloud.refuse = {"PUT": status}
                self.assertEqual((0, 2), tuple(self.json("today")[key] for key in ("shopping", "shopping_waiting")))
                told = self.works("list", "show")
                self.assertTrue("candles" in told and "napkins" in told)
                self.cloud.refuse = {}
                self.works("today")
                self.assertEqual(["candles", "napkins"], self.cloud.titles())
                self.assertEqual(0, self.waiting())

    def test_what_the_cloud_does_not_take_can_be_taken_back(self):
        for step in (("undo",), ("remove", "napkins")):
            with self.subTest(step=step):
                self.cloud.refuse = {"PUT": 415}
                self.fails("list", "add", "napkins")
                self.works("list", *step)
                self.cloud.refuse = {}
                self.works("list", "show")
                self.assertEqual([], self.cloud.titles())
                self.assertEqual(0, self.waiting())

    def test_undo_of_a_removal_brings_back_what_only_waited(self):
        self.works("list", "add", "bread")
        self.cloud.refuse = {"PUT": 415}
        self.fails("list", "add", "milk")
        self.works("list", "remove", "milk")
        self.fails("list", "undo")
        self.assertEqual(["bread"], self.cloud.titles())
        self.cloud.refuse = {}
        self.works("list", "show")
        self.assertEqual(["bread", "milk"], self.cloud.titles())

    def test_a_new_entry_the_cloud_only_seems_to_have_still_waits(self):
        self.cloud.refuse = {"PUT": 412}
        self.fails("list", "add", "milk")
        self.assertEqual(1, self.waiting())

    def test_a_later_change_of_the_same_thing_keeps_its_place(self):
        self.cloud.task("phone", "milk")
        self.cloud.refuse = {"PUT": 415}
        self.fails("list", "add", "milk")
        self.fails("list", "remove", "2 milk")
        self.assertEqual(["milk"], self.cloud.titles())
        self.cloud.refuse = {}
        self.works("list", "show")
        self.assertEqual([], self.cloud.titles())

    def test_a_wrong_password_is_not_a_cloud_that_is_away(self):
        self.cloud.refuse = {"REPORT": 401}
        self.fails("list", "show")
        self.cloud.refuse = {"REPORT": 429}
        self.fails("list", "add", "soap")
        self.fails("list", "show")
        self.cloud.refuse = {}
        self.works("list", "show")
        self.cloud.refuse = {"REPORT": 429}
        self.works("list", "add", "tea")

    def test_undo_of_a_waiting_removal_that_found_nothing_takes_nothing_else(self):
        self.works("list", "add", "bread")
        self.cloud.away = True
        self.works("list", "remove", "mlk")
        self.cloud.away = False
        self.fails("list", "undo")
        self.assertEqual(["bread"], self.cloud.titles())
        self.works("list", "undo")
        self.assertEqual([], self.cloud.titles())

    def test_undo_that_is_refused_does_not_claim_success(self):
        for _ in range(2):
            self.works("list", "add", "milk")
        self.cloud.refuse = {"PUT": 415}
        self.fails("list", "undo")
        self.assertEqual(["2 milk"], self.cloud.titles())
        self.cloud.refuse = {}
        self.works("list", "show")
        self.assertEqual(["milk"], self.cloud.titles())

    def test_undo_of_a_removal_that_never_arrived_keeps_a_change_on_the_phone(self):
        self.cloud.task("phone", "milk")
        self.cloud.lose_question_of = "DELETE"
        self.works("list", "remove", "milk")
        self.cloud.task("phone", "5 milk")
        self.works("list", "undo")
        self.cloud.away = False
        self.works("list", "show")
        self.assertEqual(["5 milk"], self.cloud.titles())

    def test_undo_of_an_entry_that_never_arrived_leaves_others_alone(self):
        self.cloud.task("phone", "2 milk")
        self.cloud.lose_question_of = "PUT"
        self.works("list", "add", "2 milk")
        self.works("list", "undo")
        self.cloud.away = False
        self.cloud.refuse = {"PUT": 415}
        self.works("list", "show")
        self.assertEqual(["2 milk"], self.cloud.titles())
        self.cloud.refuse = {}
        self.works("list", "show")
        self.assertEqual(["2 milk"], self.cloud.titles())

    def test_undo_of_something_that_is_gone_says_so(self):
        self.works("list", "add", "milk")
        self.cloud.files.clear()
        self.fails("list", "undo")

    def test_an_entry_the_cloud_never_takes_does_not_block_the_next(self):
        with mock.patch.object(Cloud, "create", taking("bread")):
            self.fails("list", "add", "milk")
            self.works("list", "add", "bread")
        self.assertEqual(["bread"], self.cloud.titles())
        self.assertEqual(1, self.waiting())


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
