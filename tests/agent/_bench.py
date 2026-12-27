import hashlib
import json
import os
import pwd
import shutil
import stat
import subprocess
import sys
import tempfile
import time
import unittest
from pathlib import Path

HERE = Path(__file__).resolve().parent
HELPERS = HERE / "stand_ins"
SOURCE = HERE.parents[1] / "scripts" / "agent"
STAND_INS = ("sudo", "runuser", "setpriv", "docker")
DAY = 86400
QUIET_DAY = 15
GIT_CONFIG = (
    '[user]\n\tname = bench\n\temail = bench\n[init]\n\tdefaultBranch = main\n[protocol "file"]\n\tallow = always\n'
    "[maintenance]\n\tauto = false\n"
)


def _namespace():
    """Returns:
        The command that lets a program mount folders of its own, or nothing
        when this machine does not allow it.
    """
    command = ["unshare", "--mount"] if os.getuid() == 0 else ["unshare", "--mount", "--map-root-user"]
    try:
        done = subprocess.run([*command, "mount", "-t", "tmpfs", "none", "/mnt"], capture_output=True, check=False)
    except FileNotFoundError:
        return []
    return command if done.returncode == 0 else []


NAMESPACE = _namespace()


def _day_of_month(moment):
    return time.gmtime(moment).tm_mday


def later(days, day_of_month):
    """Args:
        days: how many days have to pass at least.
        day_of_month: the day the result falls on.

    Returns:
        A moment in the future.
    """
    moment = time.time() + days * DAY
    while _day_of_month(moment) != day_of_month:
        moment += DAY
    return moment


def _parent(pid):
    """Args:
        pid: a process.

    Returns:
        The process that started it, or "" when it has ended meanwhile.
    """
    try:
        return Path(f"/proc/{pid}/stat").read_text(encoding="utf-8", errors="replace").rpartition(")")[2].split()[1]
    except OSError:
        return ""


def _family():
    """Returns:
        This process and everything it started that still runs. Nobody else ends one of them while the program looks.
    """
    parents = {name: _parent(name) for name in os.listdir("/proc") if name.isdigit()}
    found, more = set(), {str(os.getpid())}
    while more:
        found |= more
        more = {name for name, parent in parents.items() if parent in found} - found
    return found


def _visible(pid):
    try:
        os.readlink(f"/proc/{pid}/cwd")
        os.listdir(f"/proc/{pid}/fd")
        for table in ("maps", "environ", "mountinfo"):
            Path(f"/proc/{pid}/{table}").read_bytes()
    except OSError:
        return False
    return True


class Result:
    def __init__(self, done, record):
        self.code = done.returncode
        self.out = done.stdout
        self.err = done.stderr
        self.lines = done.stdout.splitlines()
        self.record = record

    @property
    def last(self):
        return self.lines[-1] if self.lines else ""

    def line(self, name):
        found = [line for line in self.lines if f" {name} " in f"{line} "]
        return found[0] if found else ""


class BenchCase(unittest.TestCase):
    def setUp(self):
        folder = tempfile.TemporaryDirectory(prefix="bench-", ignore_cleanup_errors=True)
        self.addCleanup(folder.cleanup)
        self.root = Path(folder.name).resolve()
        for name in (
            "tmp",
            "clones",
            "remotes",
            "program",
            "bin",
            "home",
            "docker",
            "proc",
            "memory",
            "data/logs",
            "data/sessions",
        ):
            (self.root / name).mkdir(parents=True)
        self.tmp = self.root / "tmp"
        self.clones = self.root / "clones"
        self.data = self.root / "data"
        self.program = self.root / "program"
        self.clock_memory = self.root / "memory" / "clock.json"
        self.now = later(30, QUIET_DAY)
        self.uptime_ahead = self.now - time.time()
        self.during = ""
        self.parts = {}
        self.stdout = subprocess.PIPE
        self.constants = {}
        self.wrapper = []
        self.alone = False
        self.steady_clock = True
        self.always_shown = []
        self.path = f"{self.root / 'bin'}:{os.environ['PATH']}"
        for part in SOURCE.glob("*.py"):
            shutil.copy(part, self.program)
        for name in STAND_INS:
            (self.root / "bin" / name).symlink_to(HELPERS / "stand_in.sh")
        (self.root / "home" / ".gitconfig").write_text(GIT_CONFIG, encoding="utf-8")
        self.docker(("Images", "1GB (10%)"), ("Build Cache", "0B"))
        self.containers()
        self.volumes()

    def fresh_bench(self):
        self.setUp()

    def today(self):
        return _day_of_month(time.time())

    def real(self, name):
        return shutil.which(name, path=os.environ["PATH"])

    def in_namespace(self, *command):
        """Args:
            command: mounts something and then runs the program. There it sees
                no process but its own, and the user of this test is root.
        """
        self.wrapper = [*NAMESPACE, *command]
        self.alone = True
        if os.getuid() != 0:
            self.constants |= {"AGENT_USER": "root", "ARCHIVE_OWNER": [0, 0]}

    def on_full_disk(self, folder, places):
        """Args:
            folder: the folder that lies on a disk with 8 KiB left.
            places: how many files and folders can still be made there.

        Returns:
            The Result of a run that acts, and a copy of the folder after it.
        """
        after = self.root / "after"
        self.in_namespace(str(HELPERS / "small_disk.sh"), str(folder), str(after), "8192", str(places))
        return self.run_program("--apply"), after

    def docker(self, *rows):
        (self.root / "docker" / "table").write_text("TYPE SIZE\n", encoding="utf-8")
        text = "\n".join(f"{kind}|{size}" for kind, size in rows)
        (self.root / "docker" / "rows").write_text(text, encoding="utf-8")

    def containers(self, *found):
        self.known_to_docker("names", "containers", found)

    def volumes(self, *found):
        self.known_to_docker("volume_names", "volumes", found)

    def known_to_docker(self, names, details, found):
        numbers = "\n".join(str(number) for number in range(len(found)))
        (self.root / "docker" / names).write_text(numbers, encoding="utf-8")
        (self.root / "docker" / details).write_text(json.dumps(found), encoding="utf-8")

    def replace(self, name, part, **places):
        """Args:
            name: the program that gets a stand-in for this test.
            part: what the stand-in does, a case of stand_ins/replaced.sh.
            places: what that part needs, each handed over as BENCH_ and its name.
        """
        target = self.root / "bin" / name
        target.unlink(missing_ok=True)
        target.symlink_to(HELPERS / "replaced.sh")
        self.parts[f"ACT_{name}"] = part
        self.parts |= {f"BENCH_{key.upper()}": str(value) for key, value in places.items()}

    def settings(self):
        constants = {
            "TMP_DIR": str(self.tmp),
            "DATA_DIR": str(self.data),
            "CLONES_DIR": str(self.clones),
            "AGENT_USER": pwd.getpwuid(os.getuid()).pw_name,
            "ARCHIVE_OWNER": [os.getuid(), os.getgid()],
            "PROC": str(self.root / "proc"),
            "MEMORY": str(self.clock_memory),
            "DISK_LIMIT_PERCENT": 100,
        }
        ahead = self.now - time.time()
        return json.dumps(
            {
                "program": str(self.program),
                "constants": constants | self.constants,
                "ahead": ahead,
                "uptime_ahead": self.uptime_ahead,
            }
        )

    def environment(self):
        kept = {name: value for name, value in os.environ.items() if not name.startswith(("GIT_", "XDG_"))}
        return kept | {
            "PATH": self.path,
            "HOME": str(self.root / "home"),
            "TMPDIR": str(self.tmp),
            "TZ": "UTC",
            "PYTHONDONTWRITEBYTECODE": "1",
            "BENCH_CALLS": str(self.root / "calls"),
            "BENCH_DOCKER": str(self.root / "docker"),
            "BENCH_DURING": self.during,
            "BENCH_REAL": os.environ["PATH"],
            "BENCH_ROOT": str(self.root),
        } | self.parts

    def show_processes(self):
        view = self.root / "proc"
        shutil.rmtree(view)
        view.mkdir()
        running = [] if self.alone else _family()
        shown = {name for name in running if _visible(name)} | set(self.always_shown)
        for name in [*shown, "self", "sys"]:
            (view / name).symlink_to(f"/proc/{name}")

    def remember_clock(self):
        started = self.now - time.clock_gettime(time.CLOCK_BOOTTIME) - self.uptime_ahead
        boot = Path("/proc/sys/kernel/random/boot_id").read_text(encoding="utf-8").strip()
        self.write(self.clock_memory, json.dumps({"boot": boot, "started": started, "doubt": None}))

    def start(self, *argv):
        self.show_processes()
        if self.steady_clock:
            self.remember_clock()
        command = [*self.wrapper, sys.executable, str(HELPERS / "_driver.py"), self.settings(), *argv]
        return subprocess.Popen(
            command,
            env=self.environment(),
            cwd=self.root,
            stdin=subprocess.DEVNULL,
            stdout=self.stdout,
            stderr=subprocess.PIPE,
            text=True,
            errors="surrogateescape",
            umask=0o022,
        )

    def finish(self, process):
        out, err = process.communicate(timeout=120)
        done = subprocess.CompletedProcess(process.args, process.returncode, out, err)
        return Result(done, self.record())

    def run_program(self, *argv):
        return self.finish(self.start(*argv))

    def show_constant(self, name, disk_full):
        """Args:
            name: a constant of the program.
            disk_full: whether no file can be written meanwhile.

        Returns:
            The finished process, which printed the constant.
        """
        code = f"import sys; sys.path.insert(0, {str(self.program)!r}); import cleanup; print(cleanup.{name})"
        limit = "ulimit -f 0; " if disk_full else ""
        command = ["bash", "-c", f'{limit}exec "$@"', "show", sys.executable, "-c", code]
        env = self.environment() | {"TMPDIR": str(self.tmp)}
        return subprocess.run(command, env=env, cwd=self.root, capture_output=True, text=True, check=False)

    def record(self):
        path = self.program / "last-run.txt"
        if not path.exists():
            return {}
        words = path.read_text(encoding="utf-8").split()
        return dict(word.split("=", 1) for word in words)

    def calls(self):
        return (self.root / "calls").read_text(encoding="utf-8").splitlines()

    def write(self, path, text):
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(text, encoding="utf-8")
        return path

    def work_in(self, path):
        return self.write(path, "work")

    def age(self, path, days):
        moment = self.now - days * DAY
        os.utime(path, (moment, moment), follow_symlinks=False)
        return path

    def git(self, folder, *args):
        env = self.environment() | {"GIT_CONFIG_NOSYSTEM": "1"}
        done = subprocess.run(["git", "-C", str(folder), *args], env=env, capture_output=True, text=True, check=False)
        self.assertEqual(0, done.returncode, done.stderr)
        return done.stdout.strip()

    def clone(self, path):
        """Args:
            path: where the new clone goes.

        Returns:
            The path of a clone whose only commit is pushed to its remote.
        """
        remote = self.root / "remotes" / f"{len(os.listdir(self.root / 'remotes'))}.git"
        self.git(self.root, "init", "-q", "--bare", str(remote))
        path.parent.mkdir(parents=True, exist_ok=True)
        self.git(self.root, "init", "-q", str(path))
        self.git(path, "remote", "add", "origin", str(remote))
        self.write(path / "code.txt", "code")
        self.write(path / ".gitignore", "*.db\n__pycache__/\nnode_modules/\n.venv/\n")
        self.commit(path, "first")
        self.git(path, "push", "-q", "-u", "origin", "main")
        return path

    def commit(self, path, message):
        self.git(path, "add", "-A")
        self.git(path, "commit", "-q", "--allow-empty", "-m", message)

    def assert_kept(self, path):
        return self.assert_kept_by(path, "--apply")

    def assert_kept_by(self, path, *argv):
        """Args:
            path: the work that must still be there after a run.
            argv: arguments of the run.

        Returns:
            The result of the run.
        """
        before = contents(path)
        self.assertTrue(before)
        result = self.run_program(*argv)
        self.assertEqual(before, contents(path), result.out + result.err)
        return result


class CloneCase(BenchCase):
    def setUp(self):
        super().setUp()
        self.work = self.clone(self.tmp / "work")

    def kept(self, reason):
        result = self.assert_kept(self.work)
        self.assertIn(reason, result.line("work"), result.out)
        self.assertEqual(0, result.code, result.out + result.err)

    def branch_on(self, remote):
        self.git(self.work, "checkout", "-q", "-b", "feature")
        self.commit(self.work, "only on that remote")
        self.git(self.work, "push", "-q", "-u", remote, "feature")


def _digest(path):
    if path.is_symlink() or not path.is_file():
        return ""
    return hashlib.sha256(path.read_bytes()).hexdigest()


def _inside(path):
    return [path, *sorted(path.rglob("*"))] if path.is_dir() and not path.is_symlink() else [path]


def contents(path):
    """Args:
        path: a file, a link or a folder.

    Returns:
        Type and checksum of everything in it. A missing path gives nothing.
    """
    if not os.path.lexists(path):
        return {}
    return {str(item): (stat.S_IFMT(item.lstat().st_mode), _digest(item)) for item in _inside(path)}


def listing(folder):
    """Args:
        folder: a folder.

    Returns:
        Rights, owner, size, both dates and checksum of everything in it.
    """
    found = {}
    for path in _inside(folder):
        info = path.lstat()
        facts = (info.st_mode, info.st_uid, info.st_gid, info.st_size, info.st_mtime_ns, info.st_ctime_ns)
        found[str(path)] = (*facts, _digest(path))
    return found
