from __future__ import annotations

import os
import subprocess
import sys
from pathlib import Path

import yaml

from ..walle_home.policy import PolicyError
from . import box, lan, sticks, terminal
from .book import Book, Safe, Secrets, write
from .hub import Hub, HubError
from .stages import Stages

USAGE = "usage: stick|home|restore -- <command>, or box|serial|token|secrets|policy"


def setting(name: str) -> str:
    """
    Args:
        name: a variable that scripts/household/home/config.sh exports.

    Returns:
        Its value.

    Raises:
        Stop: it is not set.
    """
    if not (value := os.environ.get(name)):
        raise terminal.Stop(f"{name} is not set; start the wizard with make")
    return value


def live() -> Path:
    return Path(setting("HOME_LIVE"))


def safe() -> Safe:
    return Safe(setting("ANSIBLE_VAULT_BIN"), setting("VAULT_PASSWORD_FILE"))


def stick(command: list[str]) -> None:
    """
    Args:
        command: lists the USB devices of the Pi.
    """

    def look() -> str:
        done = subprocess.run(
            command, stdin=subprocess.DEVNULL, stdout=subprocess.PIPE, check=False
        )
        if done.returncode:
            raise terminal.Stop("the USB devices of the Pi could not be listed")
        return done.stdout.decode("utf-8", "replace")

    screen = terminal.real()
    found = sticks.find(screen, look)
    lines = {"id": found.usb.id, "serial": found.usb.serial, "name": found.name}
    write(live() / "stick.yml", yaml.safe_dump(lines, allow_unicode=True))
    screen.tell(f"Your stick is a {found.name}. It is in the inventory now.")


def chosen() -> dict[str, str]:
    path = live() / "stick.yml"
    if not path.exists():
        raise terminal.Stop(f"{path} is missing; run make setup-home first")
    return yaml.safe_load(path.read_text(encoding="utf-8"))


def put_box() -> None:
    access = yaml.safe_load(Path(setting("HOME_ACCESS")).read_text(encoding="utf-8"))
    ways = lan.allowed(live() / "lan.yml")
    block = box.build(access["home"], chosen()["id"], setting("HOME_IPV4"), ways)
    path, name = Path(setting("HOME_PI_VARS")), setting("HOME_HOST")
    box.put(path, name, block, sys.stdin.read(), int(setting("HOME_PI_RESERVE_MB")))
    print(f"OK: the box {name} is in {path}")


def show_policy() -> None:
    book = Book(live() / "policy.yml")
    book.open()
    print(book.text, end="")


def stages(command: list[str], what: str) -> None:
    """
    Args:
        command: runs python3 in the container of Home Assistant.
        what: home or restore.
    """
    screen = terminal.real()
    with Hub(command) as hub:
        book = Book(live() / "policy.yml")
        work = Stages(screen, hub, book, safe())
        if what == "home":
            work.run()
        else:
            work.restore()


def run(words: list[str]) -> None:
    """
    Args:
        words: the command line.

    Raises:
        Stop: it is no known command, or the command could not finish.
    """
    keys = Secrets(safe(), live() / "secrets.yml")
    simple = {
        "box": put_box,
        "serial": lambda: print(chosen()["serial"]),
        "token": lambda: print(keys.token()),
        "secrets": lambda: print(keys.for_home()),
        "policy": show_policy,
    }
    match words:
        case [name] if name in simple:
            simple[name]()
        case ["stick", "--", *command] if command:
            stick(command)
        case ["home" | "restore" as what, "--", *command] if command:
            stages(command, what)
        case _:
            raise terminal.Stop(USAGE)


def main() -> int:
    try:
        run(sys.argv[1:])
    except (terminal.Stop, HubError, PolicyError) as err:
        print(f"FAIL: {terminal.plain(str(err))}", file=sys.stderr)
        return 1
    except (KeyboardInterrupt, EOFError):
        print("\nStopped. What was saved stays saved.", file=sys.stderr)
        return 130
    return 0


if __name__ == "__main__":
    sys.exit(main())
