import re
from dataclasses import dataclass

MARKER = "[CRON_FAILURE]"
STATUS = re.compile(r"^\*\*Status:\*\* (.*)$", re.MULTILINE)
PROMPT = re.compile(r"^\*\*Prompt Characters:\*\* (\d+)\n## Prompt\n\n", re.MULTILINE)
RESPONSE = re.compile(r"\n\n\*\*Response Characters:\*\* (\d+)\n## Response\n\n")
PRERUN = "## Script Error\nThe data-collection script failed."
HTTP = re.compile(r"\bHTTP(?: Error| status| code)?[ :]*([1-5]\d\d)\b", re.IGNORECASE)
CAUSES = (
    ("access", re.compile(r"\bHTTP(?: Error)?[ :]*(?:401|403)\b|\bPermissionError\b|\bPermission denied\b")),
    ("limit", re.compile(r"\bHTTP(?: Error)?[ :]*429\b|\brate.?limit|\bquota\b", re.IGNORECASE)),
    ("timeout", re.compile(r"\bScript timed out after\b")),
    (
        "network",
        re.compile(
            r"\bHTTP(?: Error)?[ :]*50[234]\b|\btimed out\b|\bnicht erreichbar\b"
            r"|\b(?:TimeoutError|URLError|ConnectionError|ConnectionResetError|ConnectionRefusedError|SSLError|gaierror)\b"
        ),
    ),
    ("interrupted", re.compile(r"\bruntime_draining\b")),
)
ERROR = re.compile(
    r"\b(TimeoutError|URLError|HTTPError|ConnectionError|ConnectionResetError|ConnectionRefusedError|SSLError"
    r"|PermissionError|FileNotFoundError|ModuleNotFoundError|ImportError|AttributeError|KeyError|IndexError|TypeError"
    r"|ValueError|JSONDecodeError|UnicodeDecodeError|OperationalError|RuntimeError|OSError|MemoryError)\b"
)


@dataclass(frozen=True)
class Finding:
    """Args:
        kind: one of the fixed kinds of the skill, never a word of the log.
        http: status code that the log names, or None.
        error: name of a known Python error, or "".
    """

    kind: str
    http: int | None
    error: str


@dataclass(frozen=True)
class FalseOk:
    """Args:
        patterns: compiled patterns of answers that hide a failure.
        longest: letters up to which an answer is compared with them.
    """

    patterns: tuple
    longest: int


def finding(form, text):
    """Args:
        form: kind that holds when the text names no known cause.
        text: untrusted text of a log.

    Returns:
        What the text says, in fixed words only.
    """
    causes = [name for name, pattern in CAUSES if pattern.search(text)]
    http, error = HTTP.search(text), ERROR.search(text)
    return Finding([*causes, form][0], int(http[1]) if http else None, error[1] if error else "")


def parts(text):
    """Args:
        text: the archive of a run with an agent.

    Returns:
        The prompt and the answer. The prompt may quote other runs, so the lengths that Hermes wrote down decide.

    Raises:
        ValueError: the archive is cut off.
    """
    prompt = PROMPT.search(text)
    if not prompt:
        before, _, answer = text.rpartition("\n## Response\n")
        return before, answer.strip()
    end = prompt.end() + int(prompt[1])
    response = RESPONSE.match(text, end)
    if not response or len(text) - response.end() != int(response[1]) + 1:
        raise ValueError("cut off")
    return text[prompt.end():end], text[response.end():].strip()


def status_finding(header, body):
    status = STATUS.search(header)
    said = status[1].casefold() if status else ""
    if said.startswith("blocked"):
        return Finding("blocked", None, "")
    if said == "script failed":
        return finding("script", body)
    return finding("monitor", body) if said == "monitor source failed" else None


def agent_finding(text, false_ok):
    prompt, answer = parts(text)
    if answer.partition("\n")[0].rstrip() == MARKER:
        return finding("declared", answer)
    if PRERUN in prompt:
        return finding("prerun", prompt.partition(PRERUN)[2].partition("\n```\n\n")[0])
    if len(answer) <= false_ok.longest and any(pattern.search(answer) for pattern in false_ok.patterns):
        return Finding("false_ok", None, "")
    return None


def judged(text, false_ok):
    """Args:
        text: the file that Hermes keeps of one run.
        false_ok: answers that hide a failure behind a good status.

    Returns:
        What went wrong, or None when the file shows no failure.

    Raises:
        ValueError: the file is not a whole record of a run.
    """
    if not text.strip():
        return None
    title, _, body = text.partition("\n")
    if not title.startswith("# Cron Job: "):
        raise ValueError("not a record of a run")
    if title.endswith(" (FAILED)"):
        return finding("run", body.rpartition("\n## Error\n")[2])
    header = body.partition("\n---\n")[0].partition("\n## Prompt\n")[0]
    failed = status_finding(header, body)
    is_of_agent = "\n## Prompt\n" in body and not STATUS.search(header)
    return agent_finding(text, false_ok) if is_of_agent else failed
