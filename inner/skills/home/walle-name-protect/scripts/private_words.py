import argparse
import os
import re
import shutil
import subprocess
import sys
import tempfile
from collections import Counter
from contextlib import contextmanager
from pathlib import Path

from readings import UNSEEN, readings, spelled

LETTER, GAP = r"[^\W_]", r"[\W_]*"
PART = re.compile(f"{LETTER}+")
NO_COMMIT = re.compile(r"0+")
COMMIT, FIELD = "\x01", "\x00"
UNSIGNED = ("-c", "log.showSignature=false", "log")
FORMAT = f"--format={COMMIT}%H"
FILES = (*UNSIGNED, f"--format={COMMIT}%H%x00%P", "--raw", "--no-abbrev", "-z", "-m", "--find-renames")
MOVED, NAMED, SUBMODULE = "RC", "ARC", "160000"
LOST = "\ufffd"
LETTERS = re.compile(rb"^encoding (?!utf-?8$)(\S+)", re.IGNORECASE | re.MULTILINE)
SIGNED = re.compile(rb"-----BEGIN (?:(?:PGP|SSH) SIGNATURE|SIGNED MESSAGE)-----.*?-----END ", re.DOTALL)
NUMBERS = re.compile(rb"(?:^ ?[A-Za-z0-9+/=]{40,}\n)+(?:^ ?[A-Za-z0-9+/=]+\n)?(?:^ ?=[A-Za-z0-9+/]{4}\n)?", re.MULTILINE)
POINTER = re.compile(rb"version https://(?:git-lfs|hawser)\.github\.com/spec/")
LOG = (
    "-c",
    "core.quotePath=false",
    *UNSIGNED,
    FORMAT,
    "--cc",
    "--unified=0",
    "--no-color",
    "--no-ext-diff",
    "--no-textconv",
)
HOOK = Path(__file__).with_name("pre-push.sh")
LIST_KEY = "walle.privateWords"
LOOKED = "WALLE_LOOKED"


def readable(data):
    """
    Args:
        data: The content of a file.

    Returns:
        Its text, None when it is no text or only points to a file that lies elsewhere.
    """
    if b"\0" in data or POINTER.match(data):
        return None
    try:
        return data.decode("utf-8")
    except UnicodeDecodeError:
        return None


def without_numbers(signature):
    return NUMBERS.sub(b"", signature[0])


def written(stored):
    """
    Args:
        stored: A commit or a tag, as git keeps it.

    Returns:
        Its texts: as UTF-8, and in the letters its header names. The numbers of a signature are left out.
    """
    data = SIGNED.sub(without_numbers, stored)
    texts, named = [data.decode("utf-8", "replace")], LETTERS.search(data.split(b"\n\n")[0])
    if named:
        try:
            texts.append(data.decode(named[1].decode("ascii", "replace"), "replace"))
        except (LookupError, UnicodeError):
            texts.append(LOST)
    return texts


def pattern(entry):
    """
    Args:
        entry: A line of the list in small letters.

    Returns:
        What finds it, however its words are joined. Initials and signs are only found as they stand there.
    """
    parts = PART.findall(entry)
    if any(len(part) > 1 for part in parts):
        return GAP.join(parts)
    return r"[\W_]+".join(re.escape(part) for part in entry.split())


def load_words(path):
    listed = readable(path.read_bytes())
    if listed is None:
        sys.exit(f"{path} is damaged, so nothing is sent; it has to be a plain text file, one entry per line, so open and save it anew")
    words = {}
    for number, line in enumerate(listed.splitlines(), 1):
        phrases = {pattern(each) for each in spelled(UNSEEN.sub("", line))} - {""}
        if phrases:
            words[number] = re.compile(f"(?<!{LETTER})(?:{'|'.join(sorted(phrases))})(?:['’]?s)?(?!{LETTER})")
    if not words:
        sys.exit(f"{path} holds no word, so nothing is sent; add one name, street or number per line")
    return words


def ended_well(process):
    if process.returncode:
        sys.exit("git could not list what this push would publish, so nothing is sent; run git fsck in this folder to see why")


def git_lines(*args):
    with subprocess.Popen(["git", *args], stdout=subprocess.PIPE) as process:
        for line in process.stdout:
            yield line.decode("utf-8", "replace").rstrip("\n")
    ended_well(process)


def left_behind(fields):
    """
    Args:
        fields: What git log prints about files, cut at each zero byte.

    Yields:
        For every file a commit leaves behind, once per parent: the commit, how many parents it has, the path, its
        content, the content before it, and whether the path is new.
    """
    commit, parents = "", 1
    for field in fields:
        entry = field.lstrip("\n")
        if entry.startswith(COMMIT):
            commit, parents = entry[1:], max(len(next(fields).split()), 1)
        elif entry.startswith(":"):
            _, mode, old, new, state = entry.split(" ")
            path = [next(fields) for _ in range(2 if state[0] in MOVED else 1)][-1]
            if mode != SUBMODULE and not NO_COMMIT.fullmatch(new):
                yield commit, parents, path, new, old, state[0] in NAMED


def versions(*tips):
    """
    Args:
        tips: Words for git log that name the commits of a push.

    Yields:
        For every file a commit leaves behind: the commit, the path, its content and the contents before it as names
        of objects, and whether the path is new. A merge is left out where one of its parents holds the same.
    """
    process = subprocess.run(["git", *FILES, *tips], stdout=subprocess.PIPE, check=False)
    ended_well(process)
    before = {}
    for commit, parents, path, new, old, is_new in left_behind(iter(process.stdout.decode("utf-8", "replace").split(FIELD))):
        known = before.setdefault((commit, path, new), [])
        known.append((old, is_new))
        if len(known) == parents:
            yield commit, path, new, [each for each, _ in known], all(fresh for _, fresh in known)


@contextmanager
def contents():
    """
    Yields:
        A function that gives the content of an object, nothing for the one that stands for no file.
    """
    command = ["git", "cat-file", "--batch"]
    with subprocess.Popen(command, stdin=subprocess.PIPE, stdout=subprocess.PIPE) as process:

        def read(name):
            if NO_COMMIT.fullmatch(name):
                return b""
            process.stdin.write(f"{name}\n".encode())
            process.stdin.flush()
            size = process.stdout.readline().split()[-1]
            if not size.isdigit():
                sys.exit(f"git does not have {name}, so nothing is sent; run git fetch and push again")
            return process.stdout.read(int(size) + 1)[:-1]

        yield read


def public_at(address):
    """
    Args:
        address: where the push goes.

    Returns:
        The commits its branches and tags are at, which everybody who sees that place has already.
    """
    if list(git_lines("ls-remote", "--get-url", address)) != [address]:
        sys.exit(
            "STOP, nothing was sent. Git would ask another place than the one this push goes to. Run the set-up of the guard again. Does it stop once more? The skill walle-name-protect says what to do."
        )
    return {line.split()[0] for line in git_lines("ls-remote", "--heads", "--tags", address)}


class Reader:
    def __init__(self, words):
        self.words = words
        self.found = set()
        self.unread = set()
        self.commit = self.path = ""

    def lines(self, text):
        """
        Args:
            text: A whole text.

        Returns:
            Word and line of everything it holds from the list.
        """
        return {
            (number, reading.count("\n", 0, hit.start()) + 1)
            for reading in readings(text)
            for number, word in self.words.items()
            for hit in word.finditer(reading)
        }

    def hits(self, text):
        return {number for number, _ in self.lines(text)}

    def often(self, text):
        """
        Args:
            text: The whole text of a file.

        Returns:
            How often it holds each word of the list.
        """
        most = Counter()
        for reading in readings(text):
            most |= Counter({number: len(word.findall(reading)) for number, word in self.words.items()})
        return most

    def scan(self, place, text):
        self.found |= {(place, number) for number in self.hits(text)}

    def shown(self, path):
        return "a file name" if self.hits(path) else path

    def diff_line(self, line):
        place = f"{self.commit[:12]} {self.shown(self.path)}"
        if line.startswith("diff --"):
            self.path = line.split(" b/")[-1].removeprefix("diff --cc ")
        elif line.startswith("new file mode"):
            self.scan(place, self.path)
        elif line.startswith(("+", "rename to ", "copy to ")):
            self.scan(place, line)
        elif line.startswith("Binary files ") and not line.endswith("/dev/null differ"):
            self.unread.add((self.commit[:12], place))

    def stored(self, place, name, data):
        """
        Args:
            place: What the report calls it.
            name: The short name of the commit or tag.
            data: What git keeps of it, with every header, because git shows a message in other letters when one says so.
        """
        texts = written(data)
        for text in texts:
            self.scan(place, text)
        if readable(data) is None or len(texts) > 1:
            self.unread.add((name, place))

    def messages(self, *tips):
        """
        Args:
            tips: Words for git log that name the commits of a push.
        """
        with contents() as read:
            for commit in git_lines("rev-list", *tips):
                self.stored(f"{commit[:12]} author or message", commit[:12], read(commit))

    def log(self, lines):
        for line in lines:
            if line.startswith(COMMIT):
                self.commit = line[1:]
            else:
                self.diff_line(line)

    def files(self, *tips):
        """
        Args:
            tips: Words for git log that name the commits of a push.
        """
        with contents() as read:
            for commit, path, new, before, is_new in versions(*tips):
                place = f"{commit[:12]} {self.shown(path)}"
                if is_new:
                    self.scan(place, path)
                text = readable(read(new))
                if text is None or (is_new and LOST in path):
                    self.unread.add((commit[:12], place))
                    continue
                known = Counter()
                for old in map(readable, map(read, before)):
                    known |= self.often(old) if old else Counter()
                self.found |= {(place, number) for number in self.often(text) - known}

    def names(self, updates):
        """
        Args:
            updates: What git would send, one line per branch or tag, as it tells a hook before a push.

        Returns:
            The newest commit or the tag of each. Their names and the texts of the tags are read on the way.
        """
        tips = []
        for update in updates:
            _, tip, name, _ = update.split()
            if NO_COMMIT.fullmatch(tip):
                continue
            tips.append(tip)
            self.scan("name of the branch or tag", name)
            if list(git_lines("cat-file", "-t", tip)) == ["tag"]:
                with contents() as read:
                    self.stored("text of the tag", tip[:12], read(tip))
        return tips

    def new(self, tips, known):
        """
        Args:
            tips: The newest commits that would become public.
            known: Commits everybody can read already. One this clone does not have is left out, so more is read.
        """
        chosen = ("--ignore-missing", *tips, "--not", *known)
        self.messages(*chosen)
        self.log(git_lines(*LOG, *chosen))
        self.files(*chosen)

    def push(self, address, updates):
        tips = self.names(updates)
        if tips:
            self.new(tips, public_at(address))

    def change(self, known, updates):
        """
        Args:
            known: The commit a change starts from, by the name this clone has for it.
            updates: The branch of the change, as git tells a hook before a push.
        """
        tips = self.names(updates)
        if tips:
            self.new(tips, [known])

    def text(self, file):
        self.scan("a file name", file.name)
        text = readable(file.read_bytes())
        if text is None:
            sys.exit(f"{self.shown(file.name)} is no text, so nothing is sent; only plain text can be read before it goes out")
        self.found |= {(f"{self.shown(file.name)}:{line}", number) for number, line in self.lines(text)}


def hooks_of(clone):
    """
    Args:
        clone: top folder of a clone.

    Returns:
        The folder git takes its hooks from, or nothing when git does not tell or names a folder among the files of the clone.
    """
    question = ["git", "-C", str(clone), "rev-parse", "--git-path", "hooks"]
    answer = subprocess.run(question, capture_output=True, text=True, check=False)
    clone = clone.resolve()
    folder = (clone / answer.stdout.rstrip("\n")).resolve()
    own_files = folder.is_relative_to(clone) and not folder.is_relative_to(clone / ".git")
    return None if answer.returncode or own_files else folder


def hooks_of_new_clones(template, clones):
    """
    Args:
        template: folder that git copies into each new clone.
        clones: folder in which they will lie.

    Returns:
        The folder a clone made from now on takes its hooks from, or nothing when that is another folder in each clone.
    """
    with tempfile.TemporaryDirectory(dir=clones) as probe:
        subprocess.run(["git", "init", "--quiet", f"--template={template}", probe], check=True)
        folder, place = hooks_of(Path(probe)), Path(probe).resolve()
        if folder == place / ".git" / "hooks":
            return template / "hooks"
        return None if folder and folder.is_relative_to(place) else folder


def own_hooks():
    """
    Returns:
        The hook as it is now and as an earlier set-up wrote it.
    """
    now = HOOK.read_text(encoding="utf-8")
    earlier = now.replace("# Param: $2 - its address\n", "").replace('push "$2"', 'push "$1"')
    return now, earlier


def put_hook(hook):
    with tempfile.TemporaryDirectory(dir=hook.parent) as beside:
        draft = Path(beside) / hook.name
        shutil.copyfile(HOOK, draft)
        draft.chmod(0o755)
        draft.replace(hook)


def guard(name, folder):
    """
    Args:
        name: of the clone, for the message.
        folder: where git takes its hooks from, or nothing.

    Returns:
        Why the clone is not guarded, or nothing.
    """
    if folder is None:
        return f"{name} is not guarded: git cannot read it, or core.hooksPath names a folder inside it; add the guard there by hand"
    hook = folder / "pre-push"
    try:
        there = hook.read_text(encoding="utf-8", errors="replace") if hook.exists() else ""
        if there and there not in own_hooks():
            joined = LIST_KEY in there
            return f"{hook} is another hook and stays: {'see that it still calls the guard' if joined else 'join them by hand'}"
        folder.mkdir(parents=True, exist_ok=True)
        put_hook(hook)
    except OSError as error:
        return f"{name} is not guarded: {error}"
    print(f"guarded: {name}")
    return None


def install(words_file, clones):
    if not clones.is_dir():
        sys.exit(f"{clones} is no folder")
    template = words_file.parent / "git-template"
    template.mkdir(exist_ok=True)
    places = {"every new clone": hooks_of_new_clones(template, clones)}
    for found in clones.rglob(".git"):
        places[str(found.parent)] = hooks_of(found.parent)
    problems = [guard(name, folder) for name, folder in places.items()]
    program = ("walle.privateGuard", Path(__file__).resolve())
    for key, value in (program, (LIST_KEY, words_file), ("init.templateDir", template)):
        subprocess.run(["git", "config", "--global", key, str(value)], check=True)
    if any(problems):
        sys.exit("\n".join(filter(None, problems)))


def report(reader, words_file):
    looked = os.environ[LOOKED].split(",") if LOOKED in os.environ else []
    unread = sorted(entry for entry in reader.unread if entry[0] not in looked)
    for _, place in unread:
        print(f"{place}: no text", file=sys.stderr)
    for place, number in sorted(reader.found):
        print(f"{place}: word {number}", file=sys.stderr)
    if reader.found:
        sys.exit(
            f"STOP, nothing was sent. The number is the line in {words_file}. Do not repeat the word anywhere."
        )
    if unread:
        commits = ",".join(sorted({commit for commit, _ in reader.unread}))
        sys.exit(
            f"STOP, nothing was sent. Open each of these files yourself. Do they show nothing private? Then push again with {LOOKED}={commits}"
        )


def arguments():
    parser = argparse.ArgumentParser()
    parser.add_argument("--words", type=Path, required=True)
    commands = parser.add_subparsers(dest="command", required=True)
    commands.add_parser("push").add_argument("address")
    commands.add_parser("change").add_argument("known")
    commands.add_parser("text").add_argument("files", type=Path, nargs="+")
    commands.add_parser("install").add_argument("clones", type=Path)
    return parser.parse_args()


def main():
    args = arguments()
    os.environ["GIT_NO_REPLACE_OBJECTS"] = "1"
    if not args.words.is_file():
        sys.exit(f"{args.words} is missing, so nothing is sent")
    reader = Reader(load_words(args.words))
    if args.command == "install":
        install(args.words.resolve(), args.clones)
        return
    if args.command == "push":
        reader.push(args.address, sys.stdin)
    elif args.command == "change":
        reader.change(args.known, sys.stdin)
    else:
        for file in args.files:
            reader.text(file)
    report(reader, args.words)


if __name__ == "__main__":
    main()
