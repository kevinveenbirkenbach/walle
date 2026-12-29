import re
import subprocess
import sys
from fnmatch import fnmatch
from typing import NamedTuple

try:
    import yaml
except ImportError:
    sys.exit(f"FAIL: {sys.executable} cannot read YAML; install the package python3-yaml")

FOUND = 3
CREDENTIALS = "credentials"
KEY = r"(?:api|access|account|auth|encryption|master|preshared|private|secret|server|session|signing)_?key"
ANYWHERE = r"(?:passwor[dt]|passwd|passphrase|kennwort|token)s?|secret"
NAMED = re.compile(rf"(?:{ANYWHERE}|(?:^|[_.-])(?:pass|psk|credential|seed|{KEY})s?)$", re.IGNORECASE)
LONGER = re.compile(rf"(?:{ANYWHERE})(?:\d+|[_.-](?:[\w.-]*[_.-])?([a-z\d]+))$", re.IGNORECASE)
TELLS_ABOUT = frozenset(
    "age alg algorithm bytes case change class command count date day days dir directory endpoint env expires expiry"
    " field file files folder format group header helper hint hour hours issuer kind label length lifetime limit manager"
    " max method min minute minutes mode month name names path pattern policy prefix prompt provider ref regex required"
    " reset rotation rounds scope scopes second seconds service size source store timeout ttl type uri url usage user"
    " username validity var variable version week".split()
)
HUMP = re.compile(r"(?<=[a-z0-9])(?=[A-Z])")
MANY = re.compile(r"(?:secrets|passwor[dt]s|passphrases)$", re.IGNORECASE)
SPOKEN = re.compile(r"(?:passwor[dt]|passphrase)s$", re.IGNORECASE)
COUNTED = re.compile(r"(?:tokens(?:[_.-][\w.-]+)?|seeds?)$", re.IGNORECASE)
QUOTED = r"\"{3}.*?(?:\"{3}|$)|'{3}.*?(?:'{3}|$)|\"[^\"]*\"|'[^']*'"
NAME = r"(?<![\w.-])([\w.-]+)[\"'`*]*\s*"
VARIABLE = re.compile(r"\{\{.*?\}\}|\$\{[^{}]*\}", re.DOTALL)
BLOCK = re.compile(r"\{%.*?%\}|\{#.*?#\}", re.DOTALL)
ALONE = re.compile(r"^\s*<>\s*$", re.MULTILINE)
EQUALS = re.compile(rf"{NAME}(?<![=!<>])=(?!=)\s*({QUOTED}|\$\([^()]*\)|\S+)")
OPTION = re.compile(rf"(?<!\S)--([\w-]+)\s+((?=\S*\d)\S{{6,}})")
WHOLE = re.compile(rf"{NAME}:\s*({QUOTED}|\S(?:.*[^\s,])?)[\s,]*$")
WORD = re.compile(rf"{NAME}:\**\s*({QUOTED}|[^\s,}}]+)(?=\s*(?:[,;]?\s*[}}\]]|,\s*[\"']?[\w.-]+[\"']?\s*:|[#(;]|$))")
REMARK = re.compile(r"(?:^|\s)#+\s*(.*)$")
HEADER = re.compile(r"\$ANSIBLE_VAULT;\d+\.\d+;AES256(?:;\S+)?")
CIPHER = re.compile(r"[0-9a-f]+")
LISTED = re.compile(r"[a-z0-9]+(?:_[a-z0-9]+)*_(?:key|password|secret|seed|token)")
FILE = r"(?:~/|\.{1,2}/|\$\w+/|/(?:data|etc|home|mnt|opt|root|run|srv|tmp|usr|var)/)[\w./@+-]*"
OPEN = re.compile(rf"|\$?<[^<>]*>|\$\{{\w+(?:[/#%][^{{}}]*|:?\?[^{{}}]*|:?-)?\}}|{FILE}|on_create|always")
SHELL = re.compile(r"\$\w+|\$\([^()]*\)?|[|>][+-]?|null|none|~|true|false|yes|no", re.IGNORECASE)
AROUND = "\"'`*,; "
INSIDE = re.compile(r"\b(?:token|password|secret_id)=[^\s\"'{]")
CALLED = re.compile(
    r"\b(?:lookup|query|q)\([^()]*\)|\|\s*(?!(?:d|default|ternary)\()\w+\([^()]*\)"
    r"|(?:\[\s*|[=!]=\s*)(?:\"[^\"]*\"|'[^']*')(?:\s*\])?|'<[^<>']*>'|\"<[^<>\"]*>\"|''|\"\""
)
LOOKED_UP = re.compile(r"(?:\$?\{\{\s*(?:[A-Za-z_(|][^{}\"']*)?\}\}[\s:_.-]*)+")
NO_VALUE = ("tag:yaml.org,2002:null", "tag:yaml.org,2002:bool")
NUMBER = ("tag:yaml.org,2002:int", "tag:yaml.org,2002:float")
YAML_FILES = ("*.yml", "*.yaml", "*.json")
TEMPLATES = ("*.yml.*", "*.yaml.*", "*.json.*")
PROSE = ("*.md", "*.txt")
NEVER = (".password", ".pass/*", "*.pass", "*.kdbx", "*vault_pass", "*vault_password", "*vault_pass.txt", "*vault_password.txt")
PICTURES = (b"\x89PNG\r\n", b"\xff\xd8\xff", b"GIF8")
SHAPES = {
    "a private key": r"-----BEGIN [A-Z ]*PRIVATE KEY-----",
    "a GitHub token": r"\b(?:gh[pousr]_[A-Za-z0-9]{36}|github_pat_\w{60})",
    "the key of an AI provider": r"\bsk-[\w-]{20}",
    "a Matrix token": r"\bsyt_[\w-]{10}",
    "a Telegram token": r"\b\d{8,10}:[\w-]{35}\b",
    "a login in an address": r"://[^/\s:@{<]*:(?!\d+/|\$\w+@)[^\s@{<]+@",
}
LINK = "160000"
NO_YAML = "it is no valid YAML, so nobody can see whether it holds a secret"
CHANGES = ["--raw", "-z", "--no-abbrev", "--no-renames", "--no-relative", "--diff-filter=d"]
EACH = ["log", "--root", "--diff-merges=separate", "--no-show-signature"]


class Entry(NamedTuple):
    mode: str
    blob: str
    path: str


def git(*words):
    return subprocess.run(["git", *words], capture_output=True, check=True).stdout


def chosen(look, ends):
    """
    Args:
        look: history for every commit there is, commits for those that a branch is about to take, detached for those that
            somebody only goes to.
        ends: the ends of what is about to be taken.

    Returns:
        How git log names these commits.
    """
    return {
        "history": ["--exclude=refs/stash", "--all"],
        "commits": [*ends, "--not", "--branches"],
        "detached": [*ends, "--not", "--branches", "--tags", "--remotes"],
    }[look]


def entries(look, ends):
    """
    Args:
        look: staged for what the next commit takes, or one of chosen().
        ends: the ends of what is about to be taken.

    Returns:
        Each new or changed file once.
    """
    command = ["diff", "--cached", *CHANGES] if look == "staged" else [*EACH, "--format=", *CHANGES, *chosen(look, ends)]
    parts = [part.decode(errors="replace") for part in git(*command).split(b"\0") if part.strip()]
    heads, paths = parts[::2], parts[1::2]
    return sorted({Entry(head.split()[1], head.split()[3], path) for head, path in zip(heads, paths, strict=True)})


def in_messages(look, ends):
    """
    Args:
        look: like the one of entries().
        ends: like those of entries().

    Returns:
        The commits whose message holds something that looks like a known kind of key, each with what it is.
    """
    if look == "staged":
        return []
    texts = git(*EACH, "--no-patch", "-z", "--format=%h %B", *chosen(look, ends)).decode(errors="replace").split("\0")
    halves = [text.partition(" ") for text in texts]
    return [(commit, wrong) for commit, _, text in halves for wrong in by_look(enumerate(text.splitlines(), 1))]


def is_encrypted(text):
    first, *rest = text.split("\n")
    lines = [line.strip() for line in rest if line.strip()]
    return bool(HEADER.fullmatch(first.strip()) and lines and all(CIPHER.fullmatch(line) for line in lines))


def is_secret_name(name):
    return bool(NAMED.search(HUMP.sub("_", name)))


def is_named_secret(name):
    """
    Args:
        name: the name of a single value.

    Returns:
        Whether the value is a secret: the name ends with the word for one, or goes on after it with a number or with
        anything that tells whose it is, and not with a word that only tells about it.
    """
    longer = LONGER.search(HUMP.sub("_", name))
    return is_secret_name(name) or bool(longer and (longer[1] or "").lower() not in TELLS_ABOUT)


def is_holder(name):
    return is_secret_name(name) or bool(MANY.search(name))


def is_open(value):
    """
    Args:
        value: what stands behind the name of a secret.

    Returns:
        Whether everybody may read it: nothing, a placeholder, a file, or something that is looked up elsewhere.
    """
    bare = value.strip(AROUND)
    if any(INSIDE.search(quoted) for quoted in re.findall(QUOTED, bare)):
        return False
    return bool(OPEN.fullmatch(bare) or LOOKED_UP.fullmatch(CALLED.sub("", bare)))


def without_places(text):
    return VARIABLE.sub(lambda found: "<>" if is_open(found[0]) else found[0], text)


def is_open_line(name, value):
    count = COUNTED.search(name) and re.fullmatch(r"\d{1,9}", value)
    return bool(count or is_open(value) or SHELL.fullmatch(value.strip(AROUND)))


def in_lines(lines, colon):
    """
    Args:
        lines: number and text of each line.
        colon: how a value behind a colon looks there, WHOLE for a line of settings, WORD where people write sentences.

    Returns:
        Which of them give a secret a plain value.
    """
    clear = [(number, without_places(text)) for number, text in lines]
    hits = [(number, hit) for number, text in clear for shape in (EQUALS, OPTION, colon) for hit in shape.findall(text)]
    wrong = [(number, name) for number, (name, value) in hits if is_named_secret(name) and not is_open_line(name, value)]
    return [f"line {number}: {name} is not encrypted" for number, name in dict.fromkeys(wrong)]


def way_to(key, pairs):
    """
    Args:
        key: the key of a value.
        pairs: every key and value beside it.

    Returns:
        The key, and for the word "value" the name of a secret that stands beside it.
    """
    named = [each for beside, each in pairs if beside.value in ("name", "key") and isinstance(each, yaml.ScalarNode)]
    return (*(each.value for each in named if key.value == "value" and is_secret_name(each.value)), str(key.value))


def leaves(node, path, seen):
    """
    Args:
        node: a part of a YAML file.
        path: the keys that lead to it.
        seen: the parts on this way, because a file can point back to itself.

    Returns:
        The path and the node of every single value below it.
    """
    if isinstance(node, yaml.ScalarNode):
        return [(path, node)]
    if node is None or id(node) in seen:
        return []
    if isinstance(node, yaml.MappingNode):
        inner = [(each, (*path, *way_to(key, node.value))) for key, each in node.value]
    else:
        inner = [(each, path) for each in node.value]
    return [leaf for each, way in inner for leaf in leaves(each, way, seen | {id(node)})]


def is_of_holder(path, node):
    """
    Args:
        path: the keys that lead to the value.
        node: the value, no number.

    Returns:
        Whether a key further up says that secrets lie below it. A sentence counts only in a list of passwords, and
        the name of another secret never.
    """
    if re.search(r"\s", node.value):
        return any(SPOKEN.search(key) for key in path[-2:-1])
    return any(is_holder(key) for key in path[:-1]) and not LISTED.fullmatch(node.value)


def is_below_secret(path, node):
    """
    Args:
        path: the keys that lead to the value; the last one is no name of a secret.
        node: the value.

    Returns:
        Whether a key further up makes it one: not when it is a sentence outside of a list of passwords, the name of
        another secret, or a number that tells a length or a time.
    """
    if path[-1] == "value" and is_secret_name(path[-2] if path[1:] else ""):
        return True
    if node.tag in NUMBER:
        return any(MANY.search(key) for key in path[-2:-1])
    return is_of_holder(path, node)


def is_plain_secret(path, node):
    """
    Args:
        path: the keys that lead to the value.
        node: the value.

    Returns:
        Whether it is a secret and everybody can read it.
    """
    if node.tag == "!vault":
        return not is_encrypted(node.value)
    if not path or node.tag == NO_VALUE[0] or is_open(node.value):
        return False
    if CREDENTIALS in path:
        return True
    if node.tag in NO_VALUE:
        return False
    if is_named_secret(path[-1]):
        return node.tag not in NUMBER or not is_open_line(path[-1], node.value)
    return is_below_secret(path, node)


def place(path):
    """
    Args:
        path: the keys that lead to a value.

    Returns:
        The same as one word, with a star for every key below the name of a secret, because such a key can be one itself.
    """
    first = next((number for number, key in enumerate(path) if key != CREDENTIALS and is_holder(key)), len(path))
    return ".".join([*path[: first + 1], *("*" for _ in path[first + 1 :])])


def in_yaml(text):
    """
    Args:
        text: a YAML file.

    Returns:
        What is wrong with it, without any value.
    """
    try:
        roots = list(yaml.compose_all(text, Loader=yaml.SafeLoader))
    except yaml.YAMLError:
        return [NO_YAML]
    found = []
    for path, node in (leaf for root in roots for leaf in leaves(root, (), frozenset())):
        inside = [] if node.tag == "!vault" else in_lines(enumerate(node.value.splitlines(), 1), WORD)
        found += [f"{place(path)} is not encrypted"] if is_plain_secret(path, node) else [f"{place(path)}, {each}" for each in inside]
    return list(dict.fromkeys(found))


def by_look(lines):
    """
    Args:
        lines: number and text of each line.

    Returns:
        Which of them hold something that looks like a known kind of key.
    """
    kinds = [(name, re.compile(shape)) for name, shape in SHAPES.items()]
    return [f"line {number}: this looks like {name}" for number, line in lines for name, shape in kinds if shape.search(line)]


def is_named(path, patterns):
    return any(fnmatch(path, pattern) or fnmatch(path, f"*/{pattern}") for pattern in patterns)


def in_text(path, text):
    """
    Args:
        path: name of the file.
        text: what it holds.

    Returns:
        What is wrong with it, without any value.
    """
    lines = list(enumerate(text.splitlines(), 1))
    if not is_named(path, YAML_FILES + TEMPLATES):
        return by_look(lines) + in_lines(lines, WORD if is_named(path, PROSE) else WHOLE)
    remarks = [(number, found[1]) for number, line in lines if (found := REMARK.search(line))]
    if is_named(path, TEMPLATES):
        text = ALONE.sub("", without_places(BLOCK.sub("", text)))
    if is_named(path, ("*.json", "*.json.*")):
        text = text.replace("\t", " ")
    found = in_yaml(text)
    if found == [NO_YAML] and is_named(path, TEMPLATES):
        found = in_lines(lines, WHOLE)
    return by_look(lines) + found + in_lines(remarks, WORD)


def wrong_in(path, data):
    """
    Args:
        path: name of the file.
        data: what it holds.

    Returns:
        What is wrong with it, without any value.
    """
    if is_named(path, NEVER):
        return ["a file of this name holds passwords and never belongs here"]
    try:
        text = data.decode()
    except UnicodeDecodeError:
        return [] if data.startswith(PICTURES) else ["it is no text, so nobody can see whether it holds a secret"]
    return [] if is_encrypted(text) else in_text(path, text)


def main(argv):
    """
    Args:
        argv: staged or history, or commits or detached and the ends of what is about to be taken.

    Returns:
        3 when a secret stands there in plain text or a file cannot be judged. Every other number but 0 means that nobody
        could look.
    """
    look, *ends = argv
    refused = in_messages(look, ends)
    for commit, message in refused:
        print(f"REFUSED: the message of {commit}: {message}; remove it from the message and commit again", file=sys.stderr)
    for entry in entries(look, ends):
        found = (
            ["it points to another repository, which nobody looked at"]
            if entry.mode == LINK
            else wrong_in(entry.path, git("cat-file", "blob", entry.blob))
        )
        for message in found:
            print(f"REFUSED: {entry.path}: {message}; encrypt it or remove the file from the commit", file=sys.stderr)
        refused += found
    return FOUND if refused else 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
