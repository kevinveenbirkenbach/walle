import json
import os
import re
import shutil
import subprocess
import time
import unittest
import unittest.mock
from pathlib import Path

from walle_films import box
from walle_films.order import read

from tests.setup.films._cloud import NAME, CloudCase

PROGRAMS = Path(__file__).with_name("programs")
RECIPE = (box.RECIPE / "Dockerfile").read_text(encoding="utf-8")
IMAGE = re.search(r"^FROM (\S+)$", RECIPE, re.MULTILINE)[1]
ENTRY = json.loads(re.search(r"^ENTRYPOINT (\[.*\])$", RECIPE, re.MULTILINE)[1])
IN_MEMORY = {"tmpfs", "mqueue"}
FOLDERS_IN_MEMORY = {word.removeprefix("--tmpfs=").partition(":")[0] for word in box.LOCKED if word.startswith("--tmpfs=")}
KILLED = 128
TRIES = 3


def docker_answers():
    return bool(shutil.which("docker")) and not subprocess.run(["docker", "info"], capture_output=True, check=False).returncode


def fetch(image):
    """Args:
        image: with its digest; the network may fail for a moment.

    Raises:
        SkipTest: it is not on this computer, and nobody gives it.
    """
    if not subprocess.run(["docker", "image", "inspect", image], capture_output=True, check=False).returncode:
        return
    for left in reversed(range(TRIES)):
        done = subprocess.run(["docker", "pull", "--quiet", image], capture_output=True, text=True, check=False)
        if not done.returncode:
            return
        if left:
            time.sleep(5)
    raise unittest.SkipTest(done.stderr)


def look_around(*lock):
    """Args:
        lock: words for docker run, before the image.

    Returns:
        What a program finds in that box, as lists of words.

    Raises:
        RuntimeError: the box did not start or the program did not end well.
    """
    with (PROGRAMS / "look_around.sh").open("rb") as program:
        done = subprocess.run(["docker", "run", "--interactive", "--rm", *lock, IMAGE, "bash", "-s"], stdin=program, capture_output=True, text=True, check=False)
    if done.returncode:
        raise RuntimeError(done.stderr)
    return [line.split(maxsplit=1) for line in done.stdout.splitlines()]


def all_of(kind, seen):
    return {words[1] for words in seen if words[0] == kind}


@unittest.skipUnless(docker_answers(), "needs Docker")
class TestLock(CloudCase):
    @classmethod
    def setUpClass(cls):
        fetch(IMAGE)
        cls.plain = look_around("--init")

    def setUp(self):
        self.addCleanup(os.umask, os.umask(0o022))
        super().setUp()
        self.order = self.put(NAME)
        with unittest.mock.patch.object(box, "run") as run:
            box.render(self.order, read(self.order), (1, 2), self.work / "piece")
        words = [*box.LOCKED, *run.call_args.args[0]]
        lock = [word for word in words[: words.index(box.NAME)] if not word.startswith(("--name=", "--gpus="))]
        self.seen = look_around(*lock)

    def test_a_page_finds_nothing_of_the_laptop_but_its_own_order(self):
        self.assertEqual(all_of("net", self.seen), {"lo"})
        self.assertEqual(all_of("mount", self.seen) - all_of("mount", self.plain), {"/order"} | FOLDERS_IN_MEMORY)
        self.assertEqual(all_of("order", self.seen), {str(file.relative_to(self.order)) for file in self.order.rglob("*") if file.is_file()})

    def test_a_page_can_write_only_what_is_gone_with_the_box(self):
        self.assertEqual(all_of("writes", self.seen), IN_MEMORY)
        rights = dict(self.seen)
        self.assertEqual((rights["Uid"], int(rights["CapEff"], 16), int(rights["CapBnd"], 16), rights["NoNewPrivs"]), ("65534", 0, 0, "1"))


class TestHang(unittest.TestCase):
    def test_a_page_that_hangs_is_ended_and_the_order_is_to_blame(self):
        limit = int(ENTRY[ENTRY.index("python3") - 1])
        words = [re.sub(r"\d+", lambda number: str(int(number[0]) / limit), word) for word in ENTRY[: ENTRY.index("python3")]]
        done = subprocess.run([*words, "bash", str(PROGRAMS / "hang.sh")], capture_output=True, text=True, timeout=60, check=False)
        self.assertEqual(done.stdout, "begun\n")
        with unittest.mock.patch.object(box, "is_there", return_value=True), self.assertRaisesRegex(box.PageFailed, f"länger als {limit // 60} Minuten"):
            box.judge(done.returncode if done.returncode >= 0 else KILLED - done.returncode, "")


if __name__ == "__main__":
    unittest.main()
