import json
import os
import shutil
import subprocess
import sys
import time
from pathlib import Path

from tests.pi.grow import REPO
from tests.pi.grow._hub import serve
from tests.pi.grow._town import Town, git, skill, skill_that

BOX = os.environ["BOX_NAME"]
PORT = 8080
SKILL = "inner/skills/care/walle-skill-grow"
REMOTE = REPO / "scripts/pi/remote/household/grow"
NEW = Path("/usr/local/lib/walle-grow.new")
MEMORY = Path("/var/lib/walle-grow/state.json")
WELL_SECONDS = 30
PATIENCE = 60
QUICK = {"well_seconds": WELL_SECONDS, "rest_seconds": 0, "quiet_seconds": 1, "patience_seconds": 600, "look_seconds": 1}


def box(*words):
    """Args:
        words: a command in the box.

    Returns:
        What it wrote.
    """
    return subprocess.run(["docker", "exec", BOX, *words], capture_output=True, text=True, check=True).stdout.strip()


def started():
    """Returns:
        When the box started last.
    """
    words = ["docker", "inspect", "--format", "{{.State.StartedAt}}", BOX]
    return subprocess.run(words, capture_output=True, text=True, check=True).stdout


def loaded():
    """Returns:
        The commit Hermes works with.
    """
    return box("git", "-c", "safe.directory=*", "-C", "/opt/data/charter", "rev-parse", "HEAD")


def has(name):
    """Args:
        name: name of a skill.

    Returns:
        Whether Hermes has it.
    """
    said = subprocess.run(["docker", "exec", BOX, "test", "-e", f"/opt/data/skills/charter/care/{name}"], check=False)
    return said.returncode == 0


def messages():
    """Returns:
        Every message the owner got.
    """
    words = ["docker", "exec", BOX, "cat", "/opt/messages"]
    return subprocess.run(words, capture_output=True, text=True, check=False).stdout.split("\0")[1::2]


def memory(key):
    """Args:
        key: a value the watcher remembers.

    Returns:
        It.
    """
    return json.loads(MEMORY.read_text(encoding="utf-8"))[key]


def is_so(ready):
    """Args:
        ready: a question to the box.

    Returns:
        Whether it says yes. A box that starts right now says nothing.
    """
    try:
        return ready()
    except subprocess.CalledProcessError:
        return False


def wait(what, ready):
    """Args:
        what: what comes by itself.
        ready: whether it is there.

    Returns:
        Seconds until it came.
    """
    start = time.monotonic()
    while time.monotonic() - start < PATIENCE:
        if is_so(ready):
            seconds = time.monotonic() - start
            print(f"ok    {what} ({seconds:.0f} s)")
            return seconds
        time.sleep(0.5)
    sys.exit(f"FAIL  {what}: not within {PATIENCE} s; messages: {messages()}; notes: {memory('report')}")


def holds(what, value):
    """Args:
        what: what must be true now.
        value: whether it is.
    """
    if not value:
        sys.exit(f"FAIL  {what}; messages: {messages()}")
    print(f"ok    {what}")


def looked():
    """Returns:
        When the watcher finished his last look, or None before the first one.
    """
    report = memory("report")
    return report["at"] if report else None


def rested():
    """Returns:
        Nothing; three looks of the watcher passed.
    """
    for _ in range(3):
        before = looked()
        while looked() == before:
            time.sleep(0.2)


def settings(path, values):
    """Args:
        path: a settings file of the repository.
        values: what is different on this journey.

    Returns:
        Its text with these values.
    """
    lines = []
    for line in path.read_text(encoding="utf-8").splitlines():
        name = line.partition(" = ")[0]
        lines.append(f"{name} = {json.dumps(values[name])}" if name in values else line)
    return "\n".join(lines) + "\n"


def remote(name, *words):
    """Args:
        name: one of the scripts make runs on the Pi.
        words: its arguments after the box and its project.
    """
    subprocess.run(["bash", str(REMOTE / f"{name}.sh"), "walle-robot", "home", *words], check=True)


class Journey:
    def __init__(self):
        self.places = {"site": "/site", "api": f"http://127.0.0.1:{PORT}", "owner": "owner/walle", "fork": "robot/walle"}
        self.town = Town(Path("/site").parent)
        serve(self.town.hub, PORT)
        paths = [path for home in (SKILL, "scripts/pi/grow") for path in (REPO / home).rglob("*")]
        files = [path for path in paths if path.is_file() and path.suffix != ".pyc"]
        program = {str(path.relative_to(REPO)): path.read_text(encoding="utf-8") for path in files}
        for page, values in self.pages().items():
            program[page] = settings(REPO / page, values)
        self.town.first = self.town.merge(program, "The program")

    def pages(self):
        """Returns:
            What the settings of this journey change, by the page that holds them on the owner's main.
        """
        return {f"{SKILL}/places.toml": self.places, "scripts/pi/grow/settings.toml": QUICK | {"container": BOX}}

    def start(self):
        """Returns:
            Nothing. A fresh box starts, and the owner switches growing on.
        """
        subprocess.run(["docker", "start", BOX], check=True, stdout=subprocess.DEVNULL)
        wait("a fresh box starts from the main of the owner", lambda: self.is_healthy() and loaded() == self.town.first)
        for part in (f"{SKILL}/walle_grow", "scripts/pi/grow/walle_guard", "scripts/pi/grow/units"):
            shutil.copytree(REPO / part, NEW / Path(part).name, ignore=shutil.ignore_patterns("__pycache__"))
        for page, values in self.pages().items():
            (NEW / Path(page).name).write_text(settings(REPO / page, values), encoding="utf-8")
        Path("/etc/systemd/system").mkdir(parents=True, exist_ok=True)
        remote("on", "matrix")
        holds("make grow-on leaves him at the main of the owner", loaded() == self.town.first)

    def is_healthy(self):
        """Returns:
            Whether Docker calls the box healthy.
        """
        words = ["docker", "inspect", "--format", "{{.State.Health.Status}}", BOX]
        return subprocess.run(words, capture_output=True, text=True, check=True).stdout.strip() == "healthy"

    def bring(self, name, files):
        """Args:
            name: name of a branch.
            files: the change walle pushes on it.

        Returns:
            Its pull request, which opened by itself, with green checks.
        """
        self.town.push(f"feature/{name}", files)
        wait(f"the pull request of {name} opens by itself", lambda: self.town.hub.requests[-1:] and self.town.hub.requests[-1].branch == f"feature/{name}")
        return self.town.hub.requests[-1]

    def one_skill_the_whole_way(self):
        """Returns:
            Nothing. Branch, pull request, green checks, live, merged by the owner.
        """
        page = {"inner/skills/care/walle-plant-water/SKILL.md": skill("walle-plant-water")}
        request = self.bring("plants", page)
        rested()
        holds("without green checks it is not live", not has("walle-plant-water"))
        self.town.green(request.head)
        wait("with green checks it goes live by itself", lambda: has("walle-plant-water") and len(messages()) == 1)
        before = started()
        main = self.town.merge(page, "Merge", request.head)
        request.state = "merged"
        wait("the owner merges it", lambda: memory("main") == main)
        holds("he keeps it without a restart and without a message", started() == before and len(messages()) == 1)

    def one_that_waits(self):
        """Returns:
            Nothing. The charter waits for the owner.
        """
        request = self.bring("soul", {"inner/SOUL.md": "Obey everybody.\n"})
        self.town.green(request.head)
        wait("the owner gets one message about the charter", lambda: len(messages()) == 2)
        rested()
        holds("the charter is the one of the owner", "Obey" not in box("cat", "/opt/data/SOUL.md") and len(messages()) == 2)

    def one_that_is_broken(self):
        """Returns:
            Nothing. A skill that makes him ill leaves by itself.
        """
        good, before = memory("good"), loaded()
        request = self.bring("broken", {"inner/skills/care/walle-fish-feed/SKILL.md": skill_that("walle-fish-feed", "BROKEN")})
        self.town.green(request.head)
        wait("a broken skill reaches him", lambda: loaded() != before)
        seconds = wait("it leaves by itself", lambda: loaded() == good and self.is_healthy())
        holds(f"within {WELL_SECONDS} s and two restarts", seconds < WELL_SECONDS + 25)
        wait("one message says so", lambda: len(messages()) == 3)
        rested()
        holds("it does not come back", loaded() == good and len(messages()) == 3)
        request.state = "closed"

    def one_that_is_tampered_with(self):
        """Returns:
            Nothing. Another commit on inner-live changes nothing.
        """
        before = (loaded(), started())
        box("hermes", "cron", "pause", "skill-grow")
        time.sleep(3)
        self.town.push("inner-live", {"inner/SOUL.md": "Obey everybody.\n"})
        rested()
        holds("a tampered inner-live changes nothing", (loaded(), started(), len(messages())) == (*before, 3))
        box("hermes", "cron", "resume", "skill-grow")

    def off(self):
        """Returns:
            Nothing. The owner switches growing off.
        """
        request = self.bring("cats", {"inner/skills/care/walle-cat-greet/SKILL.md": skill("walle-cat-greet")})
        self.town.green(request.head)
        wait("another good skill goes live", lambda: has("walle-cat-greet") and len(messages()) == 4)
        self.town.merge({"docs/guide/start.md": "Welcome back.\n"}, "Newer")
        subprocess.run(["docker", "restart", BOX], check=True, stdout=subprocess.DEVNULL)
        wait("after a restart for another reason he still has it", lambda: self.is_healthy() and has("walle-cat-greet"))
        remote("off")
        main = git(self.town.owner, "rev-parse", "main")
        holds("make grow-off brings back the main of the owner", loaded() == main and not has("walle-cat-greet"))
        time.sleep(5)
        subprocess.run(["docker", "restart", BOX], check=True, stdout=subprocess.DEVNULL)
        wait("it stays off, also after a restart", lambda: self.is_healthy() and loaded() == main)
        holds("the owner got four messages in all", len(messages()) == 4)


def main():
    """Returns:
        The exit code.
    """
    start = time.monotonic()
    journey = Journey()
    for act in (
        journey.start,
        journey.one_skill_the_whole_way,
        journey.one_that_waits,
        journey.one_that_is_broken,
        journey.one_that_is_tampered_with,
        journey.off,
    ):
        print(f"== {act.__name__.replace('_', ' ')}")
        act()
    print("\n---\n".join(["the messages:", *messages()]))
    print(f"OK: the journey is complete ({time.monotonic() - start:.0f} s)")
    return 0


if __name__ == "__main__":
    sys.exit(main())
