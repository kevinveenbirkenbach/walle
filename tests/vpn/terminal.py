from __future__ import annotations

import os
import pty
import select
import time
from pathlib import Path


def _read(master: int, seen: str, wanted: str, deadline: float) -> tuple[str, bool]:
    while wanted not in seen:
        ready, _, _ = select.select([master], [], [], max(0, deadline - time.time()))
        if not ready:
            raise TimeoutError(seen)
        try:
            data = os.read(master, 4096)
        except OSError:
            return seen, True
        if not data:
            return seen, True
        seen += data.decode(errors="replace")
    return seen, False


def run(
    command: list[str],
    env: dict[str, str],
    cwd: Path,
    answers: list[tuple[str, str]],
    limit: float = 60,
) -> tuple[int, str]:
    """Args:
        command: program and arguments.
        env: its whole environment.
        cwd: where it runs.
        answers: text to wait for and what a person types then.
        limit: seconds for the whole run.

    Returns:
        Exit status and everything the terminal showed.

    Raises:
        TimeoutError: a prompt or the end did not come in time.
    """
    child, master = pty.fork()
    if child == 0:
        os.chdir(cwd)
        os.execvpe(command[0], command, env)
    shown, deadline = "", time.time() + limit
    ended = False
    for prompt, answer in answers:
        seen, ended = _read(master, "", prompt, deadline)
        shown += seen
        if ended:
            break
        os.write(master, answer.encode() + b"\n")
    if not ended:
        shown += _read(master, "", "\0", deadline)[0]
    os.close(master)
    return os.waitstatus_to_exitcode(os.waitpid(child, 0)[1]), shown
