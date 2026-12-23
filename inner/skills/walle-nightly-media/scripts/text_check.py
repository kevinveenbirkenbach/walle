import hashlib
import ipaddress
import re
import unicodedata

from failure import Failure
from name_list import find_names, fold
from run_folder import LANGUAGE, TEXT, place, read_file
from seal import seal

TITLE_LIMIT = 60
HERMES_NOTICES = re.compile(r"\A(?:\s*⚠.*\n)+\s*")
MARKUP = re.compile(
    r"[*`#<>_~|\\\[\]]|&#?\w+;|^\s*(?:[-+•]|\d{1,3}[.)])\s|^\s*(?:-{3,}|={3,})\s*$"
)
ENDLESS = re.compile(r"\S{200,}")
MAIL = re.compile(r"[^\s@]+@[^\s@]+\.\w+")
GAP = r"[ ./()\u2010-\u2015-]{0,3}"
PRIVATE = {
    "a handle": re.compile(r"@\w|\w@"),
    "a web address": re.compile(
        r"\b[a-z][a-z0-9+.-]*://|\bwww\.|(?<!\w)(?:[\w-]+\.)+[^\W\d_]{2,}", re.I
    ),
    "a phone number": re.compile(
        rf"(?<!\w)(?<!\d\.)(?:(?:\+|00)[1-9](?:{GAP}\d){{6}}"
        rf"|(?:\(0\)? ?|0)[1-9]\d(?:{GAP}\d){{4}}"
        r"|0[1-9](?:[ .-]\d\d){4}(?!\d)"
        r"|\(?[2-9]\d\d\)?[ .-]{1,2}\d{3}[ .-]\d{4}(?!\d))"
    ),
    "a token-like string": re.compile(
        r"(?=[\w+/=]*(?:\d[+/=_]*[^\W\d_]|[^\W\d_][+/=_]*\d|[a-z][A-Z]))[\w+/=]{16,}"
        r"|(?=[\w-]*(?:\d(?!(?:st|nd|rd|th|s)\b)[^\W\d_]|[^\W\d_]\d|[a-z][A-Z]))(?:[^\W_]{4,}-){2,}[^\W_]{4,}"
        r"|\d{9,}"
    ),
}
IPV4 = re.compile(r"(?<![\w.])\d{1,3}(?:\.\d{1,3}){3}(?!\.?\w)")
IPV6 = re.compile(r"(?<![0-9a-f:])[0-9a-f:]*:[0-9a-f:]*:[0-9a-f:]*(?!\w)", re.I)


def is_ipv6(value):
    """Args:
        value: a string of hex digits and colons.

    Returns:
        True when it is an IPv6 address with at least one digit from 0 to 9.
    """
    try:
        ipaddress.IPv6Address(value)
    except ValueError:
        return False
    return re.search(r"\d", value) is not None


def has_ip_address(line):
    """Args:
        line: one line of text.

    Returns:
        True when the line holds an IPv4 or IPv6 address.
    """
    found = IPV6.findall(line)
    found += [candidate.removesuffix(":") for candidate in found]
    found += [candidate.removeprefix(":") for candidate in found]
    return bool(IPV4.search(line)) or any(map(is_ipv6, found))


def has_invisible(line):
    """Args:
        line: one line of text.

    Returns:
        True when the line holds a control or another invisible character.
    """
    return any(unicodedata.category(sign).startswith("C") for sign in line)


def lines_with(test, lines):
    """Args:
        test: function that tells whether a line has the problem.
        lines: the lines to test.

    Returns:
        Numbers of the lines with the problem.
    """
    return [number for number, line in enumerate(lines, start=1) if test(line)]


def find_private(text, names):
    """Args:
        text: the text to check.
        names: patterns from read_names.

    Returns:
        Pairs of a kind of private data and the lines that hold it.
    """
    whole = [unicodedata.normalize("NFKC", line) for line in text.split("\n")]
    lines = [ENDLESS.sub(" ", line) for line in whole]
    rest = [MAIL.sub(" ", line) for line in lines]
    tests = {kind: test.search for kind, test in PRIVATE.items()}
    tests |= {"an IP address": has_ip_address, "an invisible character": has_invisible}
    return [
        ("a listed name", find_names(text, names)),
        ("a word without an end", lines_with(ENDLESS.search, whole)),
        ("a mail address", lines_with(MAIL.search, lines)),
        *((kind, lines_with(test, rest)) for kind, test in tests.items()),
    ]


def describe(found):
    """Args:
        found: pairs of a kind of problem and its line numbers.

    Returns:
        One phrase for each kind that has a line.
    """
    return [
        f"{kind} in line {' and '.join(str(number) for number in numbers)}"
        for kind, numbers in found
        if numbers
    ]


def slug(title):
    """Args:
        title: the title.

    Returns:
        The title in lower case letters a to z, digits and hyphens.
    """
    return re.sub(r"[^a-z0-9]+", "-", fold(title)).strip("-")


def check_title(lines):
    """Args:
        lines: the lines of the text.

    Returns:
        Phrases for all problems of the title.
    """
    title = lines[0].strip()
    problems = []
    if not slug(title):
        problems.append("no title with a letter or digit in line 1")
    if len(title) > TITLE_LIMIT:
        problems.append(f"a title longer than {TITLE_LIMIT} characters in line 1")
    if len(lines) > 1 and lines[1].strip():
        problems.append("no empty line below the title in line 2")
    return problems


def check_text(run, text, names, words):
    """Args:
        run: the open run.
        text: the draft, with the title in its first line below the notices of Hermes.
        names: patterns from read_names.
        words: lowest and highest allowed number of words below the title.

    Returns:
        Path of the transcript and its number of words.

    Raises:
        Failure: the text breaks a rule.
    """
    text = HERMES_NOTICES.sub("", text).rstrip() + "\n"
    lines = text.split("\n")
    markup = ("markup", lines_with(MARKUP.search, lines))
    problems = check_title(lines) + describe([*find_private(text, names), markup])
    count = len(" ".join(lines[1:]).split())
    if not words[0] <= count <= words[1]:
        problems.append(f"{count} words instead of {words[0]} to {words[1]}")
    if problems:
        raise Failure(f"The text has {', '.join(problems)}.")
    name = f"{run.day}-{slug(lines[0])}-{LANGUAGE}{TEXT}"
    seal(run, {name: hashlib.sha256(text.encode()).hexdigest()})
    return place(run, name, text), count


def check_private(path, kind, names):
    """Args:
        path: path of a text that leaves the box.
        kind: what the text is, for the message.
        names: patterns from read_names.

    Raises:
        Failure: the text is missing, empty or holds private data.
    """
    problems = describe(find_private(read_file(path), names))
    if problems:
        raise Failure(f"The {kind} has {', '.join(problems)}.")
