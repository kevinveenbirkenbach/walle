import unittest
from unittest import mock

from scripts.backup.pi.walle_backup import repo, restore
from scripts.backup.pi.walle_backup.run import Failure

CONFIG = mock.Mock(box="box", project="p", folder="/f")


class FakeBox:
    name = "box"

    def __init__(self, mark, content):
        self.content, self.on, self.settings = content, not mark, {restore.MARK: mark}
        self.saved, self.fails = {}, ""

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
        if " ".join(words).startswith(self.fails or "never"):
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


class UndoTest(unittest.TestCase):
    def undo(self, box):
        with mock.patch.object(restore, "Box", return_value=box):
            return restore.undo(CONFIG)

    def test_nothing_happens_without_a_restore(self):
        box = FakeBox("", "present")
        self.assertFalse(self.undo(box))
        self.assertEqual((box.content, box.on), ("present", True))

    def test_a_half_made_snapshot_is_never_brought_back(self):
        box = FakeBox(f"{restore.HALTED} {restore.RUNNING}", "present")
        box.saved[restore.BEFORE] = ("half", {})
        self.assertTrue(self.undo(box))
        self.assertEqual((box.content, box.on, box.saved, box.setting(restore.MARK)), ("present", True, {}, ""))

    def test_a_half_replaced_box_gets_its_state_back(self):
        for before, on in ((restore.RUNNING, True), (restore.STOPPED, False)):
            with self.subTest(before=before):
                box = FakeBox(f"{restore.REPLACING} {before}", "half")
                box.saved[restore.BEFORE] = ("present", {restore.MARK: f"{restore.HALTED} {before}"})
                self.assertTrue(self.undo(box))
                self.assertEqual((box.content, box.on, box.setting(restore.MARK)), ("present", on, ""))


class ReplaceTest(unittest.TestCase):
    def setUp(self):
        self.attempt = mock.Mock()
        self.late = mock.Mock(return_value=0)

    def replace(self, box, unsaved=False):
        second = mock.Mock()
        swap = mock.patch.object(restore, "swap", side_effect=lambda own, *_: setattr(own, "content", "copy"))
        with (
            swap,
            mock.patch.object(restore, "Box", return_value=box),
            mock.patch.object(restore, "attempt", self.attempt),
            mock.patch.object(restore.withdrawn, "late", self.late),
        ):
            restore.replace(CONFIG, second, unsaved)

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


if __name__ == "__main__":
    unittest.main()
