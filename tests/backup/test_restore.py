import unittest
from unittest import mock

from scripts.backup.pi.walle_backup import restore
from scripts.backup.pi.walle_backup.run import Failure

CONFIG = mock.Mock(box="box", project="p", folder="/f")


class FakeBox:
    name = "box"

    def __init__(self, mark="", content="present"):
        self.content, self.on, self.settings = content, not mark, {restore.MARK: mark}
        self.saved, self.fails = {}, ""

    def setting(self, name):
        return self.settings[name] if name in self.settings else ""

    def running(self):
        return self.on

    def snapshots(self):
        return list(self.saved)

    def drop_snapshot(self, name):
        self.saved.pop(name, None)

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
        box = FakeBox()
        self.assertFalse(self.undo(box))
        self.assertEqual((box.content, box.on), ("present", True))

    def test_a_half_made_snapshot_is_never_brought_back(self):
        box = FakeBox(mark=f"{restore.HALTED} {restore.RUNNING}")
        box.saved[restore.BEFORE] = ("half", {})
        self.assertTrue(self.undo(box))
        self.assertEqual((box.content, box.on, box.saved, box.setting(restore.MARK)), ("present", True, {}, ""))

    def test_a_half_replaced_box_gets_its_state_back(self):
        for before, on in ((restore.RUNNING, True), (restore.STOPPED, False)):
            with self.subTest(before=before):
                box = FakeBox(mark=f"{restore.REPLACING} {before}", content="half")
                box.saved[restore.BEFORE] = ("present", {restore.MARK: f"{restore.HALTED} {before}"})
                self.assertTrue(self.undo(box))
                self.assertEqual((box.content, box.on, box.setting(restore.MARK)), ("present", on, ""))


class ReplaceTest(unittest.TestCase):
    def replace(self, box):
        second = mock.Mock()
        swap = mock.patch.object(restore, "swap", side_effect=lambda own, *_: setattr(own, "content", "copy"))
        with swap, mock.patch.object(restore, "Box", return_value=box), mock.patch.object(restore, "attempt"):
            restore.replace(CONFIG, second)

    def test_the_copy_replaces_a_running_box(self):
        box = FakeBox()
        box.settings[restore.START] = "true"
        self.replace(box)
        self.assertEqual((box.content, box.on, box.saved), ("copy", True, {}))
        self.assertEqual((box.setting(restore.START), box.setting(restore.MARK)), ("true", ""))

    def test_a_failed_step_brings_the_state_before_back(self):
        for step in ("snapshot create", "config set box boot.autostart=false"):
            with self.subTest(step=step):
                box = FakeBox()
                box.fails = step
                with self.assertRaises(Failure):
                    self.replace(box)
                self.assertEqual((box.content, box.on, box.saved, box.setting(restore.MARK)), ("present", True, {}, ""))


if __name__ == "__main__":
    unittest.main()
