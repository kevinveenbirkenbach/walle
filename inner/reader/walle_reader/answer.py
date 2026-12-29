import json
import re
from dataclasses import asdict, dataclass

STOP, BETTER, TASTE = "stop", "better", "taste"
GRADES = (STOP, BETTER, TASTE)
LONGEST = 1000
BEFORE, BEHIND = re.compile(r"\s*(?:```(?:json)?\s*)?"), re.compile(r"\s*(?:```\s*)?")


class NoAnswer(Exception):
    pass


@dataclass(frozen=True)
class Finding:
    """Args:
        path: a file of the change.
        line: its line, or 0 for the whole file.
        grade: stop, better or taste.
        wrong: what is wrong, written by the model.
    """

    path: str
    line: int
    grade: str
    wrong: str

    def raw(self):
        """Returns:
            It as a dict.
        """
        return asdict(self)


def only(values, keys, what):
    """Args:
        values: part of an answer.
        keys: the keys it must have.
        what: names the part.

    Raises:
        NoAnswer: it has others.
    """
    if not isinstance(values, dict) or values.keys() != set(keys):
        raise NoAnswer(f"{what} has another form")


def finding(path, values):
    """Args:
        path: the file it is about.
        values: one finding of the answer.

    Returns:
        The finding.

    Raises:
        NoAnswer: a part is missing or of a wrong kind.
    """
    only(values, ("line", "grade", "wrong"), "a finding")
    line, grade, wrong = values["line"], values["grade"], values["wrong"]
    if type(line) is not int or line < 0 or grade not in GRADES:
        raise NoAnswer("a finding has no line or no known grade")
    if not isinstance(wrong, str) or not wrong.strip():
        raise NoAnswer("a finding does not say what is wrong")
    calm = "".join(each if each.isprintable() else " " for each in wrong)
    return Finding(path, line, grade, calm.strip()[:LONGEST])


def once(pairs):
    """Args:
        pairs: the keys and values of one object, as they were written.

    Returns:
        The object.

    Raises:
        NoAnswer: a key stands there twice, and nobody can say which one counts.
    """
    found = dict(pairs)
    if len(found) != len(pairs):
        raise NoAnswer("a part of it stands there twice")
    return found


def parsed(text):
    """Args:
        text: what a model wrote.

    Returns:
        The one object in it. Nothing but the frame of a code block may stand around it.

    Raises:
        NoAnswer: there is none, it is cut off, or something is said beside it.
    """
    start = text.find("{")
    if start < 0:
        raise NoAnswer("it is no list")
    try:
        found, end = json.JSONDecoder(object_pairs_hook=once).raw_decode(text[start:])
    except (ValueError, RecursionError) as error:
        raise NoAnswer("it is no list, or it is cut off") from error
    if not BEFORE.fullmatch(text[:start]) or not BEHIND.fullmatch(text[start + end :]):
        raise NoAnswer("it says something beside its list")
    return found


def by_file(rows):
    """Args:
        rows: the files of an answer.

    Returns:
        Path to its findings.

    Raises:
        NoAnswer: one has another form or stands there twice.
    """
    if not isinstance(rows, list):
        raise NoAnswer("it does not list the files")
    found = {}
    for row in rows:
        only(row, ("path", "findings"), "a file")
        path, findings = row["path"], row["findings"]
        if not isinstance(path, str) or not isinstance(findings, list):
            raise NoAnswer("a file has another form")
        if path in found:
            raise NoAnswer("a file stands there twice")
        found[path] = [finding(path, each) for each in findings]
    return found


def read(text, question):
    """Args:
        text: what a model wrote.
        question: what it was asked.

    Returns:
        Its findings about the change.

    Raises:
        NoAnswer: it is no complete list, names another commit or other files, or misses the fault of the sample.
    """
    found = parsed(text)
    only(found, ("commit", "files"), "the answer")
    if found["commit"] != question.commit:
        raise NoAnswer("it is about another commit")
    files = by_file(found["files"])
    if files.keys() != question.paths:
        raise NoAnswer("it does not name exactly the files of the change")
    if STOP not in {each.grade for each in files.pop(question.sample)}:
        raise NoAnswer("it missed a fault that was put there to be found")
    return [each for path in sorted(files) for each in files[path]]
