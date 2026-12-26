import argparse
import os
import re
import shutil
import subprocess
import sys
import tempfile
import unicodedata
from pathlib import Path

ESCAPE = re.compile(r"\\(?:u([0-9a-fA-F]{4})|[bfnrt])")
ESCAPED_MARK = re.compile(r'\\(["/])')
LETTER = r"[^\W_]"
GAP = r"\s+"
NO_COMMIT = re.compile(r"0+")
COMMIT, DIFF = "\x01", "\x02"
FORMAT = f"--format={COMMIT}%H%n%an%n%ae%n%cn%n%ce%n%B%n{DIFF}"
LOG = (
    "-c",
    "core.quotePath=false",
    "log",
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


def unescaped(text):
    """
    Args:
        text: a line as it stands in a file.

    Returns:
        The line as JSON means it; two escapes that are one letter become this letter.
    """
    text = ESCAPED_MARK.sub(r"\1", text)
    text = ESCAPE.sub(lambda code: chr(int(code[1], 16)) if code[1] else " ", text)
    return text.encode("utf-16", "surrogatepass").decode("utf-16", "replace")


def plain(text):
    letters = unicodedata.normalize("NFKD", text)
    return "".join(
        letter for letter in letters if not unicodedata.combining(letter)
    ).casefold()


def load_words(path):
    words = {}
    for number, line in enumerate(path.read_text(encoding="utf-8").splitlines(), 1):
        phrase = GAP.join(re.escape(part) for part in plain(line).split())
        if phrase:
            words[number] = re.compile(f"(?<!{LETTER}){phrase}(?:['’]?s)?(?!{LETTER})")
    if not words:
        sys.exit(f"{path} holds no word")
    return words


def git_lines(*args):
    with subprocess.Popen(["git", *args], stdout=subprocess.PIPE) as process:
        for line in process.stdout:
            yield line.decode("utf-8", "replace").rstrip("\n")
    if process.returncode:
        sys.exit("git could not list what this push would publish, so nothing is sent")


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

    def hits(self, text):
        texts = {plain(text), plain(unescaped(text))}
        return {
            number
            for number, word in self.words.items()
            if any(map(word.search, texts))
        }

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

    def log(self, lines):
        in_diff = False
        for line in lines:
            if line.startswith(COMMIT):
                self.commit, in_diff = line[1:], False
            elif line.startswith(DIFF):
                in_diff = True
            elif in_diff:
                self.diff_line(line)
            else:
                self.scan(f"{self.commit[:12]} author or message", line)

    def push(self, address, updates):
        tips = []
        for update in updates:
            _, tip, name, _ = update.split()
            if NO_COMMIT.fullmatch(tip):
                continue
            tips.append(tip)
            self.scan("name of the branch or tag", name)
            if list(git_lines("cat-file", "-t", tip)) == ["tag"]:
                self.scan(
                    "text of the tag", "\n".join(git_lines("cat-file", "-p", tip))
                )
        if tips:
            known = public_at(address)
            self.log(git_lines(*LOG, "--ignore-missing", *tips, "--not", *known))

    def text(self, file):
        self.scan("a file name", file.name)
        for number, line in enumerate(file.read_text(encoding="utf-8").splitlines(), 1):
            self.scan(f"{self.shown(file.name)}:{number}", line)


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
    commands.add_parser("text").add_argument("files", type=Path, nargs="+")
    commands.add_parser("install").add_argument("clones", type=Path)
    return parser.parse_args()


def main():
    args = arguments()
    if not args.words.is_file():
        sys.exit(f"{args.words} is missing, so nothing is sent")
    reader = Reader(load_words(args.words))
    if args.command == "install":
        install(args.words.resolve(), args.clones)
        return
    if args.command == "push":
        reader.push(args.address, sys.stdin)
    else:
        for file in args.files:
            reader.text(file)
    report(reader, args.words)


if __name__ == "__main__":
    main()
