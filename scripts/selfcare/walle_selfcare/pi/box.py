import json
import time
from fnmatch import fnmatch
from pathlib import Path

from walle_selfcare.config import CONTAINER
from walle_selfcare.shell import CommandError, note, run

LIST = "{{.Names}}\t{{.State}}\t{{.Status}}"
HEALTH = ("unhealthy", "healthy", "starting")
STATE = "/run/walle/state.json"
QUIET = ("muted", "guest")
SOON = 20
RESTART = 50
WHOLE = 60
LAST = 10
MOST = 200


def health(status):
    """Args:
        status: status column of docker ps, such as "Up 2 hours (healthy)".

    Returns:
        One of HEALTH, or "" for a container without a health check.
    """
    _, _, mark = status.partition("(")
    return next((word for word in HEALTH if word in mark), "")


class Box:
    def __init__(self, instance, project):
        """Args:
            instance: Incus instance walle lives in.
            project: Incus project of that instance.
        """
        self.start = ["incus", "exec", instance, "--project", project, "--"]
        self.grant(WHOLE)

    def grant(self, seconds):
        """Args:
            seconds: time all commands from now on may take together; a slow box must not
                keep the watcher from its messages or from the shutdown.
        """
        self.until = time.monotonic() + seconds

    def inside(self, command, seconds, text):
        """Args:
            command: program and arguments, run as root of the box.
            seconds: time after which it is given up.
            text: what it reads on standard input.

        Returns:
            What it wrote; the box is not trusted, so callers check every value.

        Raises:
            CommandError: it failed, or no time is left for the box.
        """
        left = self.until - time.monotonic()
        if left <= 0:
            raise CommandError(f"no time left for {command[0]} in the box")
        return run([*self.start, *command], min(seconds, left), text)

    def containers(self):
        """Returns:
            Name, state and health of each container, names checked.
        """
        found = []
        lines = self.inside(
            ["docker", "ps", "-a", "--format", LIST], SOON, ""
        ).splitlines()
        for line in lines[:MOST]:
            parts = line.split("\t")
            if len(parts) == 3 and CONTAINER.fullmatch(parts[0]):
                name, state, status = parts
                found.append({"name": name, "state": state, "health": health(status)})
        return found

    def backup_runs(self, backup, containers):
        """Args:
            backup: the table [backup] of the config.
            containers: what containers returned.

        Returns:
            True while a backup runs on the Pi or in the box, and when nobody can tell.
        """
        for container in containers:
            if container["state"] == "running" and any(
                fnmatch(container["name"], pattern) for pattern in backup["containers"]
            ):
                return True
        if not backup["units"]:
            return False
        ask = ["systemctl", "list-units", "--type=service", "--plain", "--no-legend"]
        ask += ["--state=activating,running", *backup["units"]]
        try:
            return bool(
                run(ask, SOON, "").strip() or self.inside(ask, SOON, "").strip()
            )
        except CommandError as error:
            note(f"cannot tell whether a backup runs: {error}")
            return True

    def docker(self, verb, name, seconds):
        """Args:
            verb: pause, unpause or restart.
            name: container.
            seconds: time after which it is given up.

        Returns:
            True when Docker did it.
        """
        try:
            self.inside(["docker", verb, name], seconds, "")
            return True
        except CommandError as error:
            note(f"{verb} {name}: {error}")
            return False

    def unload(self, name):
        """Args:
            name: container of Ollama.

        Returns:
            True when no local model is left in memory.
        """
        ask = ["docker", "exec", name, "ollama"]
        try:
            models = self.inside([*ask, "ps"], SOON, "").splitlines()[1:]
            for model in models[:MOST]:
                self.inside([*ask, "stop", "--", model.split()[0]], SOON, "")
            return True
        except (CommandError, IndexError) as error:
            note(f"unload the models of {name}: {error}")
            return False

    def tell(self, hot, since, values):
        """Args:
            hot: True to show the state hot, False to take it back.
            since: UTC time.
            values: what walle may know about his computer.
        """
        script = (Path(__file__).parent / "tell.sh").read_text(encoding="utf-8")
        command = ["bash", "-s", "--", "hot" if hot else "cool", since]
        command.append(json.dumps(values))
        self.grant(LAST)
        self.inside(command, LAST, script)

    def say(self, command, text):
        """Args:
            command: program of the box that speaks its last argument.
            text: what he says into the room.

        Returns:
            True when he said it; muted and guest keep him quiet.
        """
        try:
            shown = json.loads(self.inside(["cat", STATE], SOON, ""))
            if shown["state"] in QUIET:
                return False
            self.inside([*command, text], SOON, "")
            return True
        except (CommandError, KeyError, TypeError, ValueError) as error:
            note(f"could not speak: {error}")
            return False
