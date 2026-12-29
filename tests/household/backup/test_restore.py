import contextlib
import unittest
import unittest.mock

from scripts.household.backup.pi.walle_backup import (
    box,
    cli,
    config,
    repo,
    restore,
    run,
    trial,
)
from scripts.household.backup.pi.walle_backup.run import Failure
from tests.household.backup._bench import Bench, FakeRepo

CONFIG = unittest.mock.Mock(box="box", project="p", folder="/f")


class FakeBox:
    name = "box"

    def __init__(self, mark, content):
        self.content, self.on, self.settings = content, not mark, {restore.MARK: mark}
        self.saved, self.fails, self.once = {}, "nothing", False

    def setting(self, name):
        return ({name: ""} | self.settings)[name]

    def running(self):
        return self.on

    def snapshots(self):
        return list(self.saved)

    def drop_snapshot(self, name):
        self.saved = {other: state for other, state in self.saved.items() if other != name}

    def run(self, *_args, **_options):
        if not self.on:
            raise Failure("off")

    def incus(self, *words):
        if " ".join(words).startswith(self.fails):
            self.fails = "nothing" if self.once else self.fails
            raise Failure("no")
        match words:
            case ("start", _):
                self.on = True
            case ("stop", *_):
                self.on = False
            case ("config", "set", _, *pairs):
                self.settings.update(pair.split("=", 1) for pair in pairs)
            case ("config", "unset", _, name):
                self.settings.pop(name)
            case ("snapshot", "create", _, name):
                self.saved[name] = (self.content, dict(self.settings))
            case ("snapshot", "restore", _, name):
                self.content, self.settings = self.saved[name][0], dict(self.saved[name][1])


class UndoTest(Bench):
    def undo(self, box):
        with unittest.mock.patch.object(restore, "Box", return_value=box):
            return restore.undo(CONFIG)

    def assert_brought_back(self, box):
        self.assertTrue(self.undo(box))
        self.assertEqual((box.content, box.on, box.saved, box.setting(restore.MARK)), ("present", True, {}, ""))

    def test_nothing_happens_without_a_restore(self):
        box = FakeBox("", "present")
        self.assertFalse(self.undo(box))
        self.assertEqual((box.content, box.on), ("present", True))

    def test_a_half_made_snapshot_is_never_brought_back(self):
        box = FakeBox(f"{restore.HALTED} {restore.RUNNING}", "present")
        box.saved[restore.BEFORE] = ("half", {})
        self.assert_brought_back(box)

    def test_a_half_replaced_box_gets_its_state_back(self):
        for before, on in ((restore.RUNNING, True), (restore.STOPPED, False)):
            with self.subTest(before=before):
                box = FakeBox(f"{restore.REPLACING} {before}", "half")
                box.saved[restore.BEFORE] = ("present", {restore.MARK: f"{restore.HALTED} {before}"})
                self.assertTrue(self.undo(box))
                self.assertEqual((box.content, box.on, box.setting(restore.MARK)), ("present", on, ""))

    def test_a_half_filled_box_comes_back_also_when_a_deploy_wiped_its_mark(self):
        config.note({"replacing": f"{restore.REPLACING} {restore.RUNNING}"})
        box = FakeBox("", "half")
        box.saved[restore.BEFORE] = ("present", {restore.MARK: f"{restore.HALTED} {restore.RUNNING}"})
        self.assert_brought_back(box)
        self.assertFalse(self.undo(box))


class ReplaceTest(Bench):
    def setUp(self):
        super().setUp()
        self.attempt = unittest.mock.Mock()
        self.late = unittest.mock.Mock(return_value=0)

    def replace(self, box, unsaved=False, torn=False):
        second = unittest.mock.Mock()

        def fill(own, *_words):
            own.content = "half" if torn else "copy"
            if torn:
                raise Failure("no space")

        swap = unittest.mock.patch.object(restore, "swap", side_effect=fill)
        with (
            swap,
            unittest.mock.patch.object(restore, "Box", return_value=box),
            unittest.mock.patch.object(restore, "attempt", self.attempt),
            unittest.mock.patch.object(restore.withdrawn, "late", self.late),
        ):
            restore.replace(CONFIG, second, {}, unsaved)

    def test_the_copy_replaces_a_running_box(self):
        box = FakeBox("", "present")
        box.settings[restore.START] = "true"
        self.replace(box)
        self.attempt.assert_called_once_with(CONFIG, repo.SAFETY, again=True)
        self.assertEqual((box.content, box.on, box.saved), ("copy", True, {}))
        self.assertEqual((box.setting(restore.START), box.setting(restore.MARK)), ("true", ""))

    def test_a_state_that_cannot_be_saved_is_replaced_only_when_the_owner_says_so(self):
        self.attempt.side_effect = Failure("the disk is full")
        box = FakeBox("", "present")
        with self.assertRaises(Failure):
            self.replace(box)
        self.assertEqual((box.content, box.on), ("present", True))
        self.replace(box, unsaved=True)
        self.assertEqual((box.content, box.on), ("copy", True))

    def test_a_withdrawal_during_the_check_stops_the_restore(self):
        self.late.return_value = 1
        box = FakeBox("", "present")
        with self.assertRaises(Failure):
            self.replace(box)
        self.assertEqual((box.content, box.on, self.attempt.called), ("present", True, False))

    def test_a_failed_step_brings_the_state_before_back(self):
        for step in ("snapshot create", "config set box boot.autostart=false"):
            with self.subTest(step=step):
                box = FakeBox("", "present")
                box.fails = step
                with self.assertRaises(Failure):
                    self.replace(box)
                self.assertEqual((box.content, box.on, box.saved, box.setting(restore.MARK)), ("present", True, {}, ""))

    def test_a_box_that_was_filled_half_or_does_not_start_gets_its_state_back(self):
        for torn, fails in ((True, "nothing"), (False, "start")):
            with self.subTest(torn=torn):
                box = FakeBox("", "present")
                box.fails, box.once = fails, True
                with self.assertRaises(Failure):
                    self.replace(box, torn=torn)
                self.assertEqual((box.content, box.on, box.saved, box.setting(restore.MARK)), ("present", True, {}, ""))
                self.assertEqual(config.read_state()["replacing"], "")


class SwapTest(Bench):
    def setUp(self):
        super().setUp()
        self.own, self.old, self.source = box.Box("box", "p"), self.place / "old", self.place / "source"
        (self.old / "deep").mkdir(parents=True)
        (self.old / "deep/chat").write_text("present", encoding="utf-8")
        self.source.mkdir()
        (self.source / "chat").write_text("copy", encoding="utf-8")
        self.own.root = lambda: self.old
        self.own.incus = unittest.mock.Mock()
        self.swap(restore, "call", lambda words: run.call([word for word in words if word != "--reflink=always"]))

    def test_the_old_disk_goes_and_the_copy_takes_its_place(self):
        for left in (True, False):
            with self.subTest(left=left):
                if not left:
                    run.call(["rm", "-rf", str(self.old)])
                restore.swap(self.own, self.source, "[]")
                self.assertEqual([path.name for path in self.old.rglob("*")], ["chat"])
                self.assertEqual((self.old / "chat").read_text(encoding="utf-8"), "copy")
                self.assertEqual((self.source / "chat").read_text(encoding="utf-8"), "copy")


class RestoreTest(Bench):
    def setUp(self):
        super().setUp()
        self.steps, self.lines = [], [trial.Line("Database", True, "5 tables", 5)]
        self.repo = FakeRepo()
        self.repo.add("/box", (repo.NIGHT, repo.GOOD), afresh=False)
        self.day = self.repo.copies()[0].day
        self.second = unittest.mock.Mock()
        self.second.incus.side_effect = lambda word, *_: self.steps.append(word)
        self.swap(restore, "Repo", self.repo)
        self.swap(restore, "second_box", lambda *_: contextlib.nullcontext(self.second))
        self.swap(restore, "wake", lambda _box: self.steps.append("wake"))
        self.swap(restore, "examine", lambda *_: self.lines)
        self.swap(restore, "replace", lambda *_: self.steps.append("replace"))
        self.swap(restore.withdrawn, "apply", self.forget)

    def forget(self, _config, box, _entries):
        self.assertIs(box, self.second)
        self.steps.append("forget")
        return "gone: 1"

    def restore(self, typed):
        with contextlib.redirect_stdout(None):
            return restore.restore(self.config, self.day, typed, unsaved=False, emptied=False)

    def test_deleted_people_go_before_the_state_is_kept_and_brought_back(self):
        self.assertIn("gone: 1", self.restore(self.day))
        first, last = self.steps[:3], self.steps[-1]
        self.assertEqual((first, last), (["wake", "forget", "snapshot"], "replace"))

    def test_another_date_or_a_failed_check_replaces_nothing(self):
        with self.assertRaises(Failure):
            self.restore("2020-01-01")
        self.assertEqual(self.steps, [])
        self.lines = [trial.Line("Database", False, "no table", 0)]
        with self.assertRaises(Failure):
            self.restore(self.day)
        self.assertNotIn("replace", self.steps)


class RecoverTest(Bench):
    def settle(self, **undo):
        with unittest.mock.patch.object(cli.restore, "undo", **undo), unittest.mock.patch.object(cli.trial, "remove"):
            cli.settle(self.config)

    def test_a_restore_that_was_cut_off_is_told(self):
        self.settle(return_value=False)
        self.assertEqual(config.read_state()["cut"], "")
        self.settle(return_value=True)
        self.assertTrue(config.read_state()["cut"])

    def test_a_restore_that_cannot_be_undone_is_told_until_it_is(self):
        with self.assertRaises(Failure):
            self.settle(side_effect=Failure("no space"))
        self.assertEqual(config.read_state()["stuck"], "no space")
        self.settle(return_value=True)
        self.assertEqual(config.read_state()["stuck"], "")

    def test_every_step_that_changes_something_puts_things_right_first(self):
        steps = []
        self.swap(run, "LOCK", self.place / "lock")
        self.swap(cli, "settle", lambda _config: steps.append("settle"))
        self.swap(cli.night, "night", lambda *_, **__: steps.append("night"))
        cli.run(self.config, cli.parser().parse_args(["now"]))
        self.assertEqual(steps, ["settle", "night"])


del Bench


if __name__ == "__main__":
    unittest.main()
