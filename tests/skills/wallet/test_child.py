import os
import socket
import subprocess
import unittest
import unittest.mock

from tests.skills.wallet._wallet import Desk, part

child, problem = part("engine.child"), part("problem")


class Folders(Desk):
    def setUp(self):
        super().setUp()
        kept = unittest.mock.patch.object(child, "give")
        kept.start()
        self.addCleanup(kept.stop)
        self.far = self.folder / "far"
        self.far.mkdir(mode=0o755)
        (self.folder / "link").symlink_to(self.far)

    def test_root_follows_no_link_that_the_wallet_program_left(self):
        with self.assertRaises(problem.Refused):
            child.folder_for("nobody", self.folder / "link")
        with self.assertRaises(problem.Refused):
            child.hand_in("nobody", self.folder / "link" / "config", b"x")
        self.assertEqual(0o755, self.far.stat().st_mode & 0o777)
        self.assertEqual([], list(self.far.iterdir()))

    def test_a_link_in_the_place_of_a_file_is_replaced(self):
        home = child.folder_for("nobody", self.folder / "home")
        (self.far / "file").write_text("old", encoding="utf-8")
        (home / "config").symlink_to(self.far / "file")
        child.hand_in("nobody", home / "config", b"new")
        self.assertEqual("old", (self.far / "file").read_text(encoding="utf-8"))
        self.assertEqual("new", (home / "config").read_text(encoding="utf-8"))
        self.assertEqual(0o600, (home / "config").lstat().st_mode & 0o777)


class Doors(unittest.TestCase):
    def test_only_the_own_program_counts_on_a_port(self):
        with socket.create_server(("127.0.0.1", 0)) as door:
            port = door.getsockname()[1]
            found = child.Child("nobody", ["true"])
            found.process = unittest.mock.Mock(pid=os.getpid())
            self.assertTrue(found.listens(port))
            with subprocess.Popen(["sleep", "60"]) as other:
                found.process = other
                self.assertFalse(found.listens(port))
                other.kill()
        found.process = unittest.mock.Mock(pid=os.getpid())
        self.assertFalse(found.listens(port))

    def test_only_a_program_that_ends_by_itself_without_an_error_ended_well(self):
        for command, well in ((["true"], True), (["false"], False), (["sleep", "60"], False)):
            found = child.Child("nobody", command)
            found.process = subprocess.Popen(command)
            with self.subTest(command=command), unittest.mock.patch.object(child, "STOPS_WITHIN", 2):
                self.assertEqual(well, found.end())
            self.assertIsNotNone(found.process.poll())


if __name__ == "__main__":
    unittest.main()
