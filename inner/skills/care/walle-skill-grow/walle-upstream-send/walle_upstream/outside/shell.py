import os
import re
import subprocess

from ..settings import Mistake

LONGEST = 1800
STATUS = re.compile(r"\bHTTP (\d{3})\b|returned error: (\d{3})")
LIMIT = re.compile(r"rate limit|too many requests|abuse detection", re.IGNORECASE)
CUT = re.compile(
    r"error connecting to|could not resolve|couldn't connect|failed to connect|no such host|timed out|timeout"
    r"|connection reset|connection refused|network is unreachable|unexpected disconnect|early EOF|hung up|: EOF"
    r"|empty reply from server|TLS recv error|SSL_ERROR_SYSCALL",
    re.IGNORECASE,
)
TURNED_AWAY = re.compile(r"^ ! \[(?:remote )?rejected\]", re.MULTILINE)
ABOUT_NAMES = re.compile(r"\brefs?\b|refspec|^ !")
GUARDED = "STOP, nothing was sent"
REAL_REASONS = (
    re.compile(r"^(?:remote: )?(.*: (?:word \d+|no text))$", re.MULTILINE),
    re.compile(r"^remote: (?:error|fatal): (.*\S)", re.MULTILINE),
    re.compile(r"^ ! \[[^\]]*\] .*\((?!.*hook declined)(.+)\)$", re.MULTILINE),
    re.compile(r"^remote: (.*\w.*)", re.MULTILINE),
    re.compile(r"^(?:fatal|error|gh): (.*\S)", re.MULTILINE),
    re.compile(r"^(.*\S)", re.MULTILINE),
)
ENDED, NOTHING = (0,), ""
QUIET = {"GIT_TERMINAL_PROMPT": "0", "GH_PROMPT_DISABLED": "1", "GIT_NO_REPLACE_OBJECTS": "1", "LC_ALL": "C"}
TOO_MANY = 429
BROKEN_SERVER = 500


class Stop(Exception):
    pass


class Limited(Stop):
    pass


class CutOff(Stop):
    pass


class Refused(Exception):
    def __init__(self, text, status):
        super().__init__(text)
        self.status = status


def reason_of(error):
    """
    Args:
        error: What a refused step raised.

    Returns:
        The line that says why. Git and gh print others before it.
    """
    found = (reason.search(str(error)) for reason in REAL_REASONS)
    return next((match[1].strip() for match in found if match), "ohne Begründung")


def status_of(text):
    found = STATUS.search(text)
    return int(found[1] if found[1] else found[2]) if found else 0


def is_refusal(text, status):
    return GUARDED in text or (not status and TURNED_AWAY.search(text) is not None)


def problem(text):
    """
    Args:
        text: What a failed gh or git wrote.

    Returns:
        The error that says what the run has to do now.
    """
    status = status_of(text)
    told = "\n".join(line for line in text.splitlines() if not ABOUT_NAMES.search(line))
    if is_refusal(text, status):
        return Refused(text, status)
    if status == TOO_MANY or LIMIT.search(told):
        return Limited(text)
    if status >= BROKEN_SERVER or (not status and CUT.search(told)):
        return CutOff(text)
    return Refused(text, status)


def run(command, folder, text, fine):
    """
    Args:
        command: The program with its arguments.
        folder: Where it runs.
        text: What it reads.
        fine: The exit codes that are an answer and no failure.

    Returns:
        The finished process.
    """
    try:
        done = subprocess.run(
            command,
            cwd=folder,
            input=text.encode(),
            env={**os.environ, **QUIET},
            capture_output=True,
            timeout=LONGEST,
            check=False,
        )
    except subprocess.TimeoutExpired as error:
        raise CutOff(f"{command[0]} gave no answer") from error
    except FileNotFoundError as error:
        raise Mistake(f"{error.filename} is missing") from error
    out, said = done.stdout.decode(errors="replace"), done.stderr.decode(errors="replace")
    if done.returncode not in fine:
        raise problem(said.strip())
    return subprocess.CompletedProcess(command, done.returncode, out, said)
