import contextlib
import dataclasses
import json
import unittest.mock

from scripts.household.backup.pi.walle_backup import repo, restore, trial, withdrawn
from scripts.household.backup.pi.walle_backup.run import Failure
from tests.household.backup._bench import Bench, FakeRepo, Here, packed

GONE, OTHER, THIRD = "20260814T193207Z", "20260901T080000Z", "20260915T080000Z"


class LinkTest(Bench):
    def setUp(self):
        super().setUp()
        self.swap(withdrawn.pkgutil, "get_data", packed(self.place))
        self.swap(withdrawn, "PROGRAM", str(self.place / "sent.pyz"))
        self.data, self.elsewhere = self.place / "data", self.place / "elsewhere"
        self.people = self.data / "people"
        for folder in (self.people, self.elsewhere):
            folder.mkdir(parents=True)
        (self.elsewhere / "person.json").write_text(json.dumps({"names": ["Quillon Testmann"]}), encoding="utf-8")
        self.config = dataclasses.replace(self.config, agent_data=str(self.data))
        self.repo = FakeRepo()
        self.repo.add("/box", (repo.NIGHT, repo.GOOD), afresh=False)
        self.replaced = self.swap(restore, "replace", unittest.mock.Mock())
        self.swap(restore, "Repo", self.repo)
        self.swap(restore, "second_box", lambda *_: contextlib.nullcontext(Here()))
        self.swap(restore, "wake", lambda _box: None)
        self.swap(restore, "examine", lambda *_: [trial.Line("Database", True, "5 tables", 5)])

    def restore(self, emptied):
        withdrawn.write_atomic(withdrawn.KEPT, withdrawn.write({GONE: "2026-10-01"}))
        with contextlib.redirect_stdout(None):
            return restore.restore(self.config, self.repo.copies()[0].day, self.repo.copies()[0].day, False, emptied)

    def link(self, name, target):
        (self.people / name).symlink_to(target)

    def test_a_copy_with_a_link_that_leads_nowhere_comes_back_after_the_correction(self):
        self.link(GONE, "/nowhere/of/walle")
        self.link(OTHER, self.elsewhere)
        with self.assertRaisesRegex(Failure, f"{GONE} leads to /nowhere/of/walle.*LINKS=empty.*names.*comes back"):
            self.restore(emptied=False)
        self.assertTrue((self.people / GONE).is_symlink())
        self.replaced.assert_not_called()
        said = self.restore(emptied=True)
        self.replaced.assert_called_once()
        self.assertIn("gone: 1", said)
        self.assertIn(f"{GONE} led to /nowhere/of/walle", said)
        self.assertFalse((self.people / GONE).is_symlink() or (self.people / GONE).exists())
        self.assertEqual((self.people / OTHER).readlink(), self.elsewhere)
        self.assertEqual([path.name for path in self.elsewhere.iterdir()], ["person.json"])

    def test_a_link_that_leads_to_something_needs_another_copy(self):
        self.link(GONE, self.elsewhere)
        for emptied in (False, True):
            with self.subTest(emptied=emptied), self.assertRaisesRegex(Failure, "another copy"):
                self.restore(emptied)
        self.replaced.assert_not_called()
        self.assertEqual((self.people / GONE).readlink(), self.elsewhere)
        self.assertEqual([path.name for path in self.elsewhere.iterdir()], ["person.json"])

    def test_a_link_that_leads_to_something_for_walle_only_needs_another_copy(self):
        (self.data / "private/friends/a").mkdir(parents=True)
        (self.data / "moved").symlink_to("/seen/by/walle/private")
        for target in ("/seen/by/walle/private/friends/a", "/seen/by/walle/moved/friends/a", "../moved/friends/a"):
            self.link(GONE, target)
            for emptied in (False, True):
                with self.subTest(target, emptied=emptied), self.assertRaisesRegex(Failure, "another copy.$"):
                    self.restore(emptied)
            (self.people / GONE).unlink()
        self.replaced.assert_not_called()

    def test_the_list_in_the_copy_itself_counts_too(self):
        (self.people / "withdrawn.csv").write_text(f"{OTHER},2026-11-01\n", encoding="utf-8")
        self.link(OTHER, "/nowhere")
        with self.assertRaisesRegex(Failure, "LINKS=empty"):
            self.restore(emptied=False)
        self.assertIn("gone: 1", self.restore(emptied=True))

    def test_the_test_start_names_every_linked_folder_also_of_people_nobody_deleted(self):
        withdrawn.rehearse(self.config, Here())
        self.link(OTHER, "/nowhere")
        self.link(THIRD, self.elsewhere)
        with self.assertRaises(Failure) as caught:
            withdrawn.rehearse(self.config, Here())
        for name in (OTHER, THIRD):
            self.assertIn(name, str(caught.exception))

    def test_an_answer_that_makes_no_sense_is_a_failure(self):
        for said in ("", "no", "7", "[[1]]"):
            with self.subTest(said), self.assertRaisesRegex(Failure, "did not say"):
                withdrawn.links(self.config, unittest.mock.Mock(**{"run.return_value": said}), withdrawn.LOOK)


del Bench


if __name__ == "__main__":
    unittest.main()
