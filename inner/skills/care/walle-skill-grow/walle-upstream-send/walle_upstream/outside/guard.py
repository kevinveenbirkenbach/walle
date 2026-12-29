import hashlib
import importlib.util
import re
import sys
from pathlib import Path

from .clone import THEIRS
from .shell import ENDED, run

SCRIPTS = Path(__file__).resolve().parents[5] / "home" / "walle-name-protect" / "scripts"
SCRIPT, READINGS = SCRIPTS / "private_words.py", SCRIPTS / "readings.py"
NO_COMMIT, STOPPED, TROUBLE = "0" * 40, 1, "Traceback"
UNREAD = ": no text"
MESSAGE, NAME, TEXT = "Nachricht oder Absender eines Commits", "ein Dateiname", "Titel oder Text"
NO_LIST, NO_ANSWER = "die private Liste fehlt", "der Wächter gab keine Antwort"
STDIN = "/dev/stdin"
HUNK = re.compile(r"(@@+) ")
HOME = r"(?:10\.\d{1,3}|192\.168|172\.(?:1[6-9]|2\d|3[01]))\.\d{1,3}\.\d{1,3}"
DASHED = r"(?:(?<=ip-)10-\d{1,3}|192-168|172-(?:1[6-9]|2\d|3[01]))-\d{1,3}-\d{1,3}"
IPV6 = r"(?<![0-9a-f])(?:fe[89ab][0-9a-f]|f[cd][0-9a-f]{2})(?::[0-9a-f]{0,4}){2,7}(?![0-9a-f])"
PAIR = "[0-9a-f]{2}"
BARE = r"(?-i:(?<![0-9A-Za-z])(?<!-[0-9A-F]{4}-)(?=\d*[A-F])(?=[A-F]*\d)[0-9A-F]{12}(?![0-9A-Za-z]))"
ADDRESS, CARD, KEY = "eine Adresse aus einem Heimnetz", "die Nummer einer Netzwerkkarte", "ein Schlüssel"
HARMLESS = {
    ADDRESS: re.compile(
        rf"(?:(?<![\d./@]){HOME}|(?<![:./@]){IPV6})/(?:3[0-2]|[12]?\d)(?=$|[\s,;|\"'`()<>*{{}}\]]|[.:!?]+(?:$|[\s\"'`)\]}}]))",
        re.IGNORECASE,
    ),
    CARD: re.compile(rf"(?:{PAIR}[:-]){{15,}}{PAIR}|(?<!\d)(?:19|20)\d\d(?:-\d\d){{5}}(?!\d)", re.IGNORECASE),
}
SHAPES = {
    ADDRESS: re.compile(rf"(?<!\d)(?:(?<!\d\.){HOME}|{DASHED})(?!\d)|{IPV6}", re.IGNORECASE),
    CARD: re.compile(
        rf"(?:{PAIR}[:-]){{5}}{PAIR}|(?=[0-9_]{{0,16}}[a-f])(?:{PAIR}_){{5}}{PAIR}"
        rf"|(?<![0-9a-f])(?=[0-9:]{{0,16}}[a-f])(?=(?:[0-9a-f]:){{0,5}}{PAIR})(?:[0-9a-f]{{1,2}}:){{5}}[0-9a-f]{{1,2}}(?![0-9a-f])"
        rf"|(?<![0-9a-f.])(?:[0-9a-f]{{4}}\.){{2}}[0-9a-f]{{4}}(?![0-9a-f.])|{BARE}",
        re.IGNORECASE,
    ),
    KEY: re.compile(
        r"PRIVATE KEY(?: BLOCK)?-----|(?<![A-Za-z0-9])(?:gh[pousr]_\w{20,}|github_pat_\w{20,}|A[KS]IA[0-9A-Z]{16}\b|glpat-[\w-]{20,}"
        r"|sk-[\w-]{20,}|xox[abprs]-[\w-]{10,}|AGE-SECRET-KEY-|eyJ[\w-]{10,}\.eyJ[\w-]{10,}"
        r"|syt_[\w=+/-]{20,}|AIza[\w-]{35})|(?<!\d)\d{8,10}:[\w-]{35}(?![\w-])"
        r"|\$ANSIBLE_VAULT;|://[^\s/:@]+:[^\s/@{$<]+@"
    ),
}


def loaded(script):
    """
    Args:
        script: What the guard of walle's own push reads a text with.

    Returns:
        Its program, so that both read it in the same forms.
    """
    plan = importlib.util.spec_from_file_location(script.stem, script)
    program = importlib.util.module_from_spec(plan)
    plan.loader.exec_module(program)
    return program


READ = loaded(READINGS)
forms, UNSEEN = READ.forms, READ.UNSEEN


def without(harmless, text):
    return harmless.sub(" ", text) if harmless else text


def kinds(text):
    read = forms(text)
    return [name for name, shape in SHAPES.items() if any(shape.search(without(HARMLESS.get(name), form)) for form in read)]


def shapes(place, text):
    return [f"{place}: {name}" for name in kinds(text)]


def added(lines):
    """
    Args:
        lines: The commits of a change as git shows them, merges with one column per parent.

    Yields:
        The file and the text of every line a commit adds.
    """
    file, columns = NAME, 0
    for line in lines:
        hunk = HUNK.match(line)
        if line.startswith("diff --"):
            columns = 0
        elif hunk and (not columns or line[:1] == "@"):
            columns = len(hunk[1]) - 1
        elif not columns and line.startswith("+++ "):
            file = line.removeprefix("+++ ").removeprefix("b/")
        elif columns and "-" not in line[:columns]:
            yield file, line[columns:]


class Guard:
    def __init__(self, words):
        self.words = words
        self.clean = set()

    def mark(self):
        """
        Returns:
            A name for the list and the search of this day. What was clean by another one is searched again.
        """
        read = (self.words, SCRIPT, READINGS, Path(__file__))
        return hashlib.sha256(b"\0".join(path.read_bytes() for path in read if path.is_file())).hexdigest()

    def asked(self, folder, text, *words):
        """
        Args:
            folder: Where the script runs.
            text: What it reads.
            words: What it is asked.

        Returns:
            One place per word of the list, without the word.
        """
        if not self.words.is_file():
            return [NO_LIST]
        done = run([sys.executable, str(SCRIPT), "--words", str(self.words), *words], folder, text, (*ENDED, STOPPED))
        if done.returncode == 0:
            return []
        places = [line for line in done.stderr.splitlines() if not line.startswith("STOP")]
        return places if places and TROUBLE not in done.stderr else [NO_ANSWER]

    def commits(self, clone, branch, head):
        """
        Args:
            clone: The copy that holds the change.
            branch: The name of the branch.
            head: Its newest commit.

        Returns:
            Where that branch holds something private, without the value.
        """
        update = f"refs/heads/{branch} {head} refs/heads/{branch} {NO_COMMIT}\n"
        return [*self.asked(clone.folder, update, "change", THEIRS), *self.by_shape(clone, branch, head)]

    def by_shape(self, clone, branch, head):
        """
        Args:
            clone: The copy that holds the change.
            branch: The name of the branch.
            head: Its newest commit.

        Returns:
            One place per private value that shows by its form, without the value.
        """
        found = [place for text in clone.writing(head) for place in shapes(MESSAGE, text)]
        found += [place for name in (branch, *clone.names(head)) for place in shapes(NAME, name)]
        held = {}
        for file, text in added(clone.patch(head)):
            for kind in kinds(text):
                held.setdefault(file, []).append(kind)
        for file, those in held.items():
            place = NAME if self.texts([file]) else file
            found += [f"{place}: {kind}" for kind in those]
        return list(dict.fromkeys(found))

    def texts(self, texts):
        """
        Args:
            texts: Finished texts, as GitHub gets them.

        Returns:
            Where they hold something private, without the value.
        """
        mark, found = self.mark(), []
        for text in filter(None, texts):
            if (mark, text) in self.clean:
                continue
            places = [f"{TEXT}: {place.rsplit(': ', 1)[-1]}" for place in self.asked(None, text, "text", STDIN)]
            places += shapes(TEXT, text)
            if not places:
                self.clean.add((mark, text))
            found += places
        return list(dict.fromkeys(found))
