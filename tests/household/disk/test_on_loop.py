import contextlib
import getpass
import io
import unittest
import unittest.mock
from pathlib import Path

from homedisk import adopt, home, prepare
from homedisk.host import RefusedError, attempt, run
from homedisk.look import look

from ._loops import FAST, FILE, FOLDER, SECRET, LoopCase, digest, mount, unlocked


class LookTest(LoopCase):
    def look(self, *answers):
        """
        Args:
            answers: what is typed at each question for a passphrase.

        Returns:
            What disk-look prints.
        """
        output = io.StringIO()
        typed = unittest.mock.Mock(side_effect=answers)
        with (
            unittest.mock.patch.object(getpass, "getpass", typed),
            contextlib.redirect_stdout(output),
        ):
            look()
        self.assertEqual(typed.call_count, len(answers))
        self.assertFalse(list(Path("/dev/mapper").glob("homedisk-look-*")))
        self.assertFalse(list(Path("/run").glob("homedisk-*")))
        return output.getvalue()

    def test_an_encrypted_disk_shows_folders_and_stays_the_same(self):
        image, _path = self.left_open("CRYPT", "ext4")
        before = digest(image)
        shown = self.look(SECRET.decode())
        self.assertIn(FOLDER, shown)
        self.assertNotIn(FILE, shown)
        self.assertEqual(digest(image), before)

    def test_xfs_and_btrfs_open_without_a_replay_and_stay_the_same(self):
        for kind in ("xfs", "btrfs"):
            with self.subTest(kind=kind):
                image, path = self.left_open("CRYPT", kind)
                before = digest(image)
                self.assertIn(FOLDER, self.look(SECRET.decode()))
                self.assertEqual(digest(image), before)
                del self.serials[path]

    def test_each_disk_of_a_btrfs_mirror_shows_the_folders_by_itself(self):
        images = self.mirror("LEFT", "RIGHT")
        before = [digest(image) for image in images]
        shown = self.look(SECRET.decode(), SECRET.decode())
        self.assertEqual(shown.count(FOLDER), 2)
        self.assertEqual([digest(image) for image in images], before)

    def test_a_plain_read_only_mount_would_have_changed_it(self):
        image, path = self.left_open("CRYPT", "ext4")
        before = digest(image)
        with unlocked(path) as device, mount(device, "-o", "ro"):
            pass
        self.assertNotEqual(digest(image), before)

    def test_a_damaged_disk_does_not_hide_the_next_one(self):
        damaged = self.image("damaged", 32)
        path = self.attach(damaged, "DAMAGED")
        self.fill(path)
        run(["debugfs", "-w", "-R", "zap_block -f <2> 0", path])
        self.attach(self.image("next", 8), "NEXT")
        shown = self.look()
        self.assertNotIn(FOLDER, shown)
        self.assertIn("NEXT", shown)

    def test_a_wrong_passphrase_shows_nothing_and_stays_the_same(self):
        image, _path = self.left_open("CRYPT", "ext4")
        before = digest(image)
        self.assertNotIn(FOLDER, self.look("one", "two", "three"))
        self.assertEqual(digest(image), before)

    def test_an_empty_disk_asks_nothing_and_stays_the_same(self):
        image = self.image("empty", 8)
        self.attach(image, "EMPTY")
        before = digest(image)
        self.assertIn("EMPTY", self.look())
        self.assertEqual(digest(image), before)

    def test_both_partitions_are_shown_and_stay_the_same(self):
        image = self.image("parts", 80)
        run(["sfdisk", "-q", str(image)], b"label: gpt\n,40M\n,\n")
        path = self.attach(image, "PARTS")
        run(["udevadm", "settle"])
        self.fill(f"{path}p1")
        run(["cryptsetup", "luksFormat", "--batch-mode", *FAST, f"{path}p2"], SECRET)
        with unlocked(f"{path}p2") as device:
            self.fill(device)
        before = digest(image)
        self.assertEqual(self.look(SECRET.decode()).count(FOLDER), 2)
        self.assertEqual(digest(image), before)


class ChangeTest(LoopCase):
    def setUp(self):
        super().setUp()
        mapper = Path("/dev/mapper/homedisk-test")
        self.enterContext(unittest.mock.patch.object(home, "MAPPER", mapper))
        self.enterContext(unittest.mock.patch.object(home, "KEYS", self.folder / "keys"))
        self.finish = unittest.mock.Mock()
        self.enterContext(unittest.mock.patch.object(prepare.termios, "tcflush"))
        self.output = self.enterContext(contextlib.redirect_stdout(io.StringIO()))

    def test_another_typed_serial_changes_nothing(self):
        image, _path = self.left_open("CRYPT", "ext4")
        before = digest(image)
        for typed in ("", "yes", "crypt", "CRYPT0"):
            with (
                self.subTest(typed=typed),
                unittest.mock.patch("builtins.input", return_value=typed),
                self.assertRaises(RefusedError),
            ):
                prepare.prepare("CRYPT", self.finish)
        self.assertEqual(digest(image), before)
        self.assertFalse(home.KEYS.exists())

    def test_a_prepared_disk_opens_with_the_key_and_the_shown_passphrase(self):
        _image, path = self.left_open("CRYPT", "ext4")
        passphrase = "aaaaa-bbbbb"
        with (
            unittest.mock.patch.object(prepare, "new_passphrase", return_value=passphrase),
            unittest.mock.patch("builtins.input", return_value="CRYPT"),
        ):
            prepare.prepare("CRYPT", self.finish)
        identity = self.finish.call_args.args[0]
        (key,) = home.KEYS.iterdir()
        self.assertEqual(key, home.key_of(identity))
        self.assertEqual(key.stat().st_mode & 0o777, 0o400)
        for secret, opens in (
            (key.read_bytes(), True),
            (passphrase.encode(), True),
            (SECRET, False),
        ):
            test = ["cryptsetup", "open", "--test-passphrase", "--key-file", "-", path]
            self.assertEqual(attempt(test, secret).returncode == 0, opens)

    def test_adopt_with_a_wrong_passphrase_changes_nothing(self):
        image, _path = self.left_open("CRYPT", "ext4")
        before = digest(image)
        with (
            unittest.mock.patch.object(getpass, "getpass", return_value="wrong"),
            self.assertRaises(RefusedError),
        ):
            adopt.adopt("CRYPT", self.finish)
        self.assertEqual(digest(image), before)
        self.finish.assert_not_called()

    def test_adopt_refuses_one_disk_of_a_mirror(self):
        images = self.mirror("LEFT", "RIGHT")
        before = [digest(image) for image in images]
        with (
            unittest.mock.patch.object(getpass, "getpass", return_value=SECRET.decode()),
            self.assertRaisesRegex(RefusedError, "^mount "),
        ):
            adopt.adopt("LEFT", self.finish)
        self.assertEqual([digest(image) for image in images], before)
        self.finish.assert_not_called()

    def test_adopt_refuses_a_link_that_leads_out_of_the_disk(self):
        image = self.image("link", 64)
        path = self.attach(image, "LINK")
        run(["cryptsetup", "luksFormat", "--batch-mode", *FAST, path], SECRET)
        with unlocked(path) as device:
            self.fill(device, [lambda folder: (folder / "shared").symlink_to("/etc")])
        before = digest(image)
        with (
            unittest.mock.patch.object(getpass, "getpass", return_value=SECRET.decode()),
            self.assertRaises(RefusedError),
        ):
            adopt.adopt("LINK", self.finish)
        self.assertEqual(digest(image), before)
        self.finish.assert_not_called()

    def test_adopt_keeps_the_content_and_adds_the_key(self):
        _image, path = self.left_open("CRYPT", "ext4")
        with unittest.mock.patch.object(getpass, "getpass", return_value=SECRET.decode()):
            adopt.adopt("CRYPT", self.finish)
        (key,) = home.KEYS.iterdir()
        test = ["cryptsetup", "open", "--test-passphrase", "--key-file", str(key), path]
        self.assertEqual(attempt(test).returncode, 0)
        with unlocked(path) as device, mount(device) as folder:
            self.assertTrue((folder / FOLDER / FILE).is_file())


if __name__ == "__main__":
    unittest.main()
