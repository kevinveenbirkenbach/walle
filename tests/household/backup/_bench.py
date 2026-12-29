import contextlib
import datetime
import subprocess
import tempfile
import unittest
import unittest.mock
import zipfile
from pathlib import Path

from scripts.household.backup.pi.walle_backup import config, night, repo, run, withdrawn

ROOT = Path(__file__).resolve().parents[3]


def packed(folder: Path):
    built = folder / "walle-backup.pyz"
    subprocess.run(["bash", str(ROOT / "scripts/household/backup/build.sh"), str(built)], check=True)

    def get_data(_package, name):
        with zipfile.ZipFile(built) as files:
            return files.read(f"walle_backup/{name}")

    return get_data


class FakeBox:
    def __init__(self, root: Path):
        self.root, self.listed = root, ""

    def frozen(self):
        return contextlib.nullcontext((self.root, "[]"))

    def shut_out(self, _folder):
        return None

    def running(self):
        return True

    def disk(self):
        return self.root

    def run(self, *words, **_options):
        return "[]" if withdrawn.LOOK in words else self.listed


class Here:
    name = "second"

    def run(self, *words, timeout, stdin=None):
        return run.call(words, stdin=stdin, timeout=timeout)

    def incus(self, *_words):
        return ""


class FakeRepo:
    def __init__(self):
        self.rows, self.torn, self.calls, self.dies, self.address = [], set(), [], False, ""

    def __call__(self, address, *_words, **_options):
        self.address = address
        return self

    def copies(self):
        return sorted(self.rows, key=lambda copy: copy.time)

    def add(self, path, tags, afresh):
        now = datetime.datetime.now().astimezone()
        self.rows.append(repo.Copy(f"copy{len(self.calls)}", now, tags, path))
        self.calls.append(afresh)
        if self.dies:
            raise run.Failure("no space left on device")
        return self.rows[-1].id

    def change(self, copy_id, **values):
        self.rows = [
            repo.Copy(**{**vars(copy), **values}) if copy.id == copy_id else copy for copy in self.rows
        ]

    def mark(self, copy_id, add, remove):
        tags = next(copy.tags for copy in self.rows if copy.id == copy_id)
        self.change(copy_id, tags=(*(tag for tag in tags if tag != remove), add))

    def redate(self, copy_id, moment):
        self.change(copy_id, time=moment)

    def patch(self, copy_id):
        self.torn.discard(copy_id)

    def forget(self, ids):
        self.rows = [copy for copy in self.rows if copy.id not in ids]

    def whole(self, copy_id):
        return copy_id not in self.torn

    def sound(self):
        return True

    def unlock(self):
        return None

    def prune(self):
        return None


class Bench(unittest.TestCase):
    def setUp(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.place = Path(folder.name)
        self.box = FakeBox(self.place / "box")
        for name in ("box", "home", "copies"):
            (self.place / name).mkdir()
        (self.place / "home/key").write_text("invented\n", encoding="utf-8")
        numbers = (7, 4, 6, "none", 22, "none", "none", "none")
        self.config = config.Config("box", "p", str(self.place / "copies"), "/data", "postgres", *numbers)
        self.swap(config, "STATE", self.place / "var/state.json")
        self.swap(withdrawn, "KEPT", self.place / "var/withdrawn.csv")
        self.swap(repo, "HOME", self.place / "home")
        self.swap(night, "RESERVE_BYTES", 4096)
        self.swap(night, "need_space", unittest.mock.Mock())
        for module in (night, withdrawn):
            self.swap(module, "Box", lambda *_: self.box)

    def swap(self, module, name, value):
        patch = unittest.mock.patch.object(module, name, value)
        self.addCleanup(patch.stop)
        return patch.start()
