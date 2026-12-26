import contextlib
import io
import json
import os
import shutil
import stat
import subprocess
import tempfile
from pathlib import Path
from unittest import TestCase, mock

from daily_life import __main__ as program
from walle_guest import devices

from .stubs import _cloud as cloud


def tmpfiles_work():
    """
    Returns:
        True when systemd-tmpfiles makes a file in a folder like the ones of these tests; it refuses where a sandbox shows the folders above with a foreign owner.
    """
    if shutil.which("systemd-tmpfiles") is None:
        return False
    with tempfile.TemporaryDirectory() as folder:
        rule, made = Path(folder) / "rule.conf", Path(folder) / "made"
        rule.write_text(f"f {made}\n", encoding="utf-8")
        subprocess.run(["systemd-tmpfiles", "--create", str(rule)], check=False, stderr=subprocess.DEVNULL)
        return made.exists()


@contextlib.contextmanager
def forced(path):
    """
    Args:
        path: a file or folder guest mode may have closed; for a moment it opens for whoever runs the tests, as it always does for root.
    """
    rights = stat.S_IMODE(path.stat().st_mode)
    path.chmod(rights | stat.S_IRWXU)
    try:
        yield
    finally:
        path.chmod(rights)


class DeviceFiles:
    def rooms(self, room):
        """
        Args:
            room: the root folder of a container in which two processes run.
        """
        for number in ("40", "41"):
            process = self.root / "rooms" / number
            (process / "ns").mkdir(parents=True)
            (process / "ns" / "mnt").symlink_to("mnt:[7]")
            (process / "root").symlink_to(room)
        self.enterContext(mock.patch.object(devices, "PROC", self.root / "rooms"))

    def container(self):
        """
        Returns:
            The device folder of a container with the camera of the box and with one the box does not have.
        """
        room = self.root / "room"
        inside = Path(f"{room}{self.root}") / "dev"
        inside.mkdir(parents=True)
        self.camera.unlink()
        for node, number in ((self.camera, 250), (inside / "video0", 250), (inside / "video2", 251)):
            os.mknod(node, stat.S_IFCHR | 0o600, os.makedev(1, number))
            node.chmod(0o660)
        self.rooms(room)
        return inside

    def secrets(self, name):
        """
        Args:
            name: a device file.

        Returns:
            A folder with a plain file of the same name.
        """
        folder = self.root / "secrets"
        folder.mkdir()
        (folder / name).touch()
        (folder / name).chmod(0o640)
        return folder

    def swap(self, path, target):
        path.rename(self.root / "away")
        path.symlink_to(target)

    def swap_after_the_look(self, path, target):
        """
        Args:
            path: what is a link by the time guest mode changes its rights.
            target: where the link leads.
        """
        put = devices.put

        def late(*arguments):
            put(*arguments)
            self.swap(path, target)

        self.enterContext(mock.patch.object(devices, "put", late))

    def terminal(self):
        """
        Returns:
            A character device that everybody may make; it is gone after the test.
        """
        pair = os.openpty()
        for handle in pair:
            self.addCleanup(os.close, handle)
        return Path(os.ttyname(pair[1]))


class ProgramCase(TestCase):
    def setUp(self):
        folder = self.enterContext(tempfile.TemporaryDirectory())
        self.cloud = self.enterContext(cloud.running(folder))
        environ = {"WALLE_CLOUD_URL": self.cloud.url, "WALLE_CLOUD_USER": cloud.USER, "WALLE_CLOUD_APP_PASSWORD": cloud.PASSWORD}
        self.enterContext(mock.patch.dict(os.environ, environ))

    def call(self, *arguments):
        """
        Args:
            arguments: words after daily-life.

        Returns:
            Exit code, standard output and standard error.
        """
        output, errors = io.StringIO(), io.StringIO()
        with contextlib.redirect_stdout(output), contextlib.redirect_stderr(errors):
            try:
                code = program.main(["--config", str(self.cloud.config), *arguments])
            except SystemExit as stop:
                code = stop.code
        return code, output.getvalue(), errors.getvalue()

    def works(self, *arguments):
        code, output, errors = self.call(*arguments)
        self.assertEqual(0, code, errors)
        return output

    def fails(self, *arguments):
        code, output, errors = self.call(*arguments)
        self.assertEqual(1, code, output)
        self.assertEqual("", output)
        self.assertEqual(1, errors.count("\n"), errors)
        return errors

    def waiting(self):
        states = (self.cloud.config.parent / "state").glob("list-*.json")
        return sum(len(json.loads(state.read_text(encoding="utf-8"))["queue"]) for state in states)

    def votes(self, voter, choice):
        """
        Args:
            voter: name of the voter.
            choice: number or name of the choice.

        Returns:
            Exit code, standard output and standard error.
        """
        with mock.patch("sys.stdin", io.StringIO(f"{voter}\n{choice}\n")):
            return self.call("vote", "add")

    def json(self, *arguments):
        return json.loads(self.works(*arguments))
