import argparse
import os
import re
import shutil
import subprocess
import sys
import unicodedata
from pathlib import Path

ESCAPE = re.compile(r"\\u([0-9a-fA-F]{4})")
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


def plain(text):
    text = ESCAPE.sub(lambda code: chr(int(code[1], 16)), text)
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


class Reader:
    def __init__(self, words):
        self.words = words
        self.found = set()
        self.unread = set()
        self.commit = self.path = ""

    def hits(self, text):
        text = plain(text)
        return {number for number, word in self.words.items() if word.search(text)}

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

    def push(self, remote, updates):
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
            self.log(git_lines(*LOG, *tips, "--not", f"--remotes={remote}"))

    def text(self, file):
        self.scan("a file name", file.name)
        for number, line in enumerate(file.read_text(encoding="utf-8").splitlines(), 1):
            self.scan(f"{self.shown(file.name)}:{number}", line)


def install(words_file, clones):
    if not clones.is_dir():
        sys.exit(f"{clones} is no folder")
    template = words_file.parent / "git-template"
    foreign = []
    for git_dir in (
        template,
        *(found for found in clones.rglob(".git") if found.is_dir()),
    ):
        hook = git_dir / "hooks" / "pre-push"
        if hook.exists() and LIST_KEY.encode() not in hook.read_bytes():
            foreign.append(f"{hook} is another hook and stays: join them by hand")
            continue
        hook.parent.mkdir(parents=True, exist_ok=True)
        shutil.copyfile(HOOK, hook)
        hook.chmod(0o755)
        print(f"guarded: {git_dir}")
    guard = ("walle.privateGuard", Path(__file__).resolve())
    for key, value in (guard, (LIST_KEY, words_file), ("init.templateDir", template)):
        subprocess.run(["git", "config", "--global", key, str(value)], check=True)
    if foreign:
        sys.exit("\n".join(foreign))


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
    commands.add_parser("push").add_argument("remote")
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
        reader.push(args.remote, sys.stdin)
    else:
        for file in args.files:
            reader.text(file)
    report(reader, args.words)


if __name__ == "__main__":
    main()
