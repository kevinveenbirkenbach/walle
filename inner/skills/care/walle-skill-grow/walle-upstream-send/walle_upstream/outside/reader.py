import json
import os
import re
import signal
import subprocess
import sys
import time
from dataclasses import dataclass
from pathlib import Path

from .clone import THEIRS

PLACE = Path("/opt/data/charter/inner/reader")
LONGEST, LONGEST_REPORT, LONGEST_PURPOSE = 2400, 60, 400
GO, WAIT, REPAIR = "go", "wait", "repair"
STOP, GRADES = "stop", {"stop", "better", "taste"}
PARTS, PARTS_OF_A_FINDING = {"verdict", "text", "findings"}, {"path", "line", "grade", "wrong"}
WAITS = re.compile(r"(\S+ \S+) waits: (.+)")
FAILED = "FAIL: "
NO_ANSWER, NO_TIME = "He gave no answer that can be used.", "This run had no time left for him."


@dataclass(frozen=True)
class Answer:
    word: str
    text: str
    findings: tuple


def once(pairs):
    """
    Args:
        pairs: The keys and values of one object, as they were written.

    Returns:
        The object, when no key stands there twice.
    """
    found = dict(pairs)
    if len(found) != len(pairs):
        raise ValueError("a key stands there twice")
    return found


def is_finding(found):
    if not isinstance(found, dict) or found.keys() != PARTS_OF_A_FINDING:
        return False
    return found["grade"] in GRADES and type(found["line"]) is int and all(isinstance(found[part], str) for part in ("path", "wrong"))


def understood(said):
    """
    Args:
        said: What the second reader printed.

    Returns:
        His answer. Everything that is not exactly one makes the change wait, also a yes beside a fault.
    """
    try:
        found = json.loads(said, object_pairs_hook=once)
        word, text, findings = found["verdict"], found["text"], found["findings"]
        is_whole = found.keys() == PARTS and word in (GO, WAIT, REPAIR) and bool(text.strip()) and isinstance(findings, list)
        is_whole = is_whole and all(map(is_finding, findings))
    except (ValueError, RecursionError, KeyError, TypeError, AttributeError):
        return Answer(WAIT, NO_ANSWER, ())
    is_stopped = is_whole and any(each["grade"] == STOP for each in findings)
    if not is_whole or is_stopped != (word == REPAIR):
        return Answer(WAIT, NO_ANSWER, ())
    return Answer(word, text, tuple(findings))


def ask(seconds, *words):
    """
    Args:
        seconds: So long he may take.
        words: What the second reader is asked. He is the one the owner has merged, not one of walle's own copies.

    Returns:
        What he printed, or nothing, and why he failed, or nothing.
    """
    command = [sys.executable, "-P", "-B", "-m", "walle_reader", str(PLACE), *words]
    env = {**os.environ, "PYTHONPATH": str(PLACE)}
    pipe = subprocess.PIPE
    try:
        child = subprocess.Popen(command, env=env, stdin=subprocess.DEVNULL, stdout=pipe, stderr=pipe, start_new_session=True)
    except OSError:
        return "", NO_ANSWER
    with child:
        try:
            said, wrong = (part.decode(errors="replace") for part in child.communicate(timeout=seconds))
        except subprocess.TimeoutExpired:
            os.killpg(child.pid, signal.SIGKILL)
            return "", NO_ANSWER
    if child.returncode == 0:
        return said, ""
    reasons = [line.removeprefix(FAILED) for line in wrong.splitlines() if line.startswith(FAILED)]
    return "", reasons[-1] if reasons else NO_ANSWER


class Reader:
    def __init__(self):
        self.unread = {}
        self.left = LONGEST

    def read(self, clone, head, name, purpose):
        """
        Args:
            clone: The copy that holds the change.
            head: Its newest commit.
            name: What the change is called as long as it lives.
            purpose: What it is for.

        Returns:
            The answer of the second reader. Only the word go is a yes. All answers of one run share one time.
        """
        calm = "".join(sign if sign.isprintable() else " " for sign in purpose)[:LONGEST_PURPOSE]
        words = {"repo": clone.folder, "base": clone.known(THEIRS), "commit": head, "name": name, "purpose": calm}
        begun = time.monotonic()
        said, why = ask(self.left, "read", *(f"--{word}={value}" for word, value in words.items())) if self.left > 0 else ("", NO_TIME)
        self.left -= time.monotonic() - begun
        answer = Answer(WAIT, why, ()) if why else understood(said)
        self.unread.pop(name, None)
        if answer.word == WAIT:
            self.unread[name] = answer.text
        return answer

    def waiting(self):
        """
        Returns:
            Why each change waits that he has not let through, as his report says it.
        """
        said, _ = ask(LONGEST_REPORT, "report")
        found = (WAITS.fullmatch(line) for line in said.splitlines())
        return {match[1]: match[2] for match in found if match} | self.unread
