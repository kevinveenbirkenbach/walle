import re
from dataclasses import dataclass
from pathlib import PurePosixPath

from walle_grow.changes import FILES, sizes
from walle_grow.git import FOREIGN
from walle_grow.github import plain
from walle_grow.pages import page_texts
from walle_grow.proofs import test_reasons

OWNER, WALLE, GITHUB = "owner", "walle", "github"
HELD = "action_required"
PART = r"[A-Za-z0-9_][A-Za-z0-9_.@+-]*"
LONGEST = 200
ORDINARY = re.compile(f"{PART}(/{PART})*")
MODEL = re.compile(r"^Model:[ \t]*(.*)$", re.MULTILINE)
UNREADABLE = "Nobody can read it: it is too large or broken."
BUILT = {".pyc", ".pyo", ".so"}
KNOWN = {"inner/SOUL.md": "his charter", "access.yml": "the list of what his box may reach"}


@dataclass(frozen=True)
class Reason:
    """Args:
        who: whose turn it is: OWNER, WALLE or GITHUB.
        text: why the pull request waits, in plain words.
    """

    who: str
    text: str


@dataclass(frozen=True)
class Base:
    """Args:
        main: newest commit of the owner's main.
        known: every file of it.
        rules: the owner's rules, read from there.
    """

    main: str
    known: dict
    rules: object


def below(path, places):
    """Args:
        path: a file.
        places: files or folders.

    Returns:
        Whether the file is one of them or lies in one.
    """
    return any(path == place or path.startswith(f"{place}/") for place in places)


def some(paths):
    """Args:
        paths: at least one file.

    Returns:
        Those the owner knows by another name, or else the first one, and how many more there are.
    """
    first = [f"{KNOWN[path]} ({path})" for path in paths if path in KNOWN] or paths[:1]
    more = len(paths) - len(first)
    return " and ".join([*first, *([f"{more} more"] if more else [])])


def ordinary(path):
    """Args:
        path: a file.

    Returns:
        Whether git, a shell and a terminal all read its name the same way, and no program looks for it unasked.
    """
    return len(path) <= LONGEST and ORDINARY.fullmatch(path) is not None


def is_protected(path, rules):
    """Args:
        path: a file.
        rules: the owner's rules.

    Returns:
        Whether it belongs to a protected skill or to a test of one.
    """
    parts = path.lower().split("/")
    if not rules.protected.keys().isdisjoint([*parts, *(part.partition(".")[0] for part in parts)]):
        return True
    return any(below(path, places) for places in rules.protected.values())


def is_built(path):
    """Args:
        path: a file.

    Returns:
        Whether a program is built into it that nobody can read, and that can run in place of the one beside it.
    """
    place = PurePosixPath(path.lower())
    return "__pycache__" in place.parts or place.suffix in BUILT


def place_reasons(found, rules):
    """Args:
        found: every file the pull request changes.
        rules: the owner's rules.

    Returns:
        Why its places keep it waiting.
    """
    paths = [each.path for each in found]
    if not all(ordinary(path) for path in paths):
        return [Reason(OWNER, "It holds a file with an unusual name.")]
    kinds = (
        ("{}. Only you decide about that.", lambda path: not below(path, rules.folders)),
        ("{}, which belongs to a protected skill.", lambda path: is_protected(path, rules)),
        ("{}, a built program that nobody can read.", is_built),
        ("{}, which programs read as orders.", lambda path: PurePosixPath(path).name.lower() in rules.orders),
    )
    held = [(text, [path for path in paths if belongs(path)]) for text, belongs in kinds]
    return [Reason(OWNER, "It changes " + text.format(some(those))) for text, those in held if those]


def content_reasons(git, found, rules):
    """Args:
        git: repository that holds the files.
        found: every file the pull request changes.
        rules: the owner's rules.

    Returns:
        Why the kind or the size of a file keeps it waiting.
    """
    fresh = [each for each in found if each.new is not None]
    linked = [each.path for each in fresh if each.new.mode not in FILES]
    if linked:
        return [Reason(OWNER, f"{some(linked)} is a link or another repository, not a file.")]
    weight = sizes(git, [each.new.blob for each in fresh])
    heavy = [each.path for each in fresh if weight[each.new.blob] > rules.largest_file]
    return [Reason(OWNER, f"{some(heavy)} is larger than {rules.largest_file // 1024} KB.")] if heavy else []


def model_reasons(git, main, head, rules):
    """Args:
        git: repository that holds the commits.
        main: newest commit of the owner's main.
        head: newest commit of the pull request.
        rules: the owner's rules.

    Returns:
        Why a commit keeps it waiting.
    """
    said = git.raw("log", "-z", "--format=%H%n%B", f"{main}..{head}", limit=FOREIGN)
    commits = said.decode("utf-8", errors="replace")
    if not commits:
        return [Reason(WALLE, "It holds nothing that your main does not have already.")]
    for commit in commits.rstrip("\0").split("\0"):
        name, message = commit.split("\n", 1)
        models = [each.strip() for each in MODEL.findall(message)]
        if not models:
            return [Reason(OWNER, f"It does not say which AI wrote it (commit {name[:7]}). Let walle add that, or merge it if you have read it.")]
        strange = [model for model in models if model not in rules.models]
        if strange:
            return [Reason(OWNER, f"An AI that is not on your list wrote it: {plain(strange[0])} (commit {name[:7]}).")]
    return []


def judge(git, base, head, found):
    """Args:
        git: repository that holds the commits.
        base: what the owner has.
        head: newest commit of the pull request.
        found: every file the pull request changes.

    Returns:
        Every reason why it does not go live by itself, without the checks on GitHub.
    """
    rules = base.rules
    if len(found) > rules.most_files:
        return [Reason(OWNER, f"It changes more than {rules.most_files} files.")]
    reasons = place_reasons(found, rules) or content_reasons(git, found, rules)
    if reasons:
        return reasons
    texts = [*test_reasons(base.known, found, rules.tests), *page_texts(git, found, rules)]
    return [*(Reason(OWNER, text) for text in texts), *model_reasons(git, base.main, head, rules)]


def newest(runs):
    """Args:
        runs: runs of the owner's workflows.

    Returns:
        The newest one of each workflow, by its file.
    """
    return {run.path: run for run in sorted(runs, key=lambda run: run.number)}


def numbers(runs):
    """Args:
        runs: runs of the owner's workflows on exactly the newest commit.

    Returns:
        The number of the newest one of each workflow, or of none when one of them is not green.
    """
    found = newest(runs)
    is_green = all(run.status == "completed" and run.conclusion == "success" for run in found.values())
    return {path: run.number for path, run in found.items()} if is_green else {}


def check_reasons(runs, rules):
    """Args:
        runs: runs of the owner's workflows on exactly the newest commit.
        rules: the owner's rules.

    Returns:
        Why the checks keep it waiting. The newest run of a workflow counts.
    """
    latest = newest(runs)
    ended = {path: run.conclusion for path, run in latest.items() if run.status == "completed"}
    if HELD in ended.values():
        return [Reason(OWNER, "GitHub asks for your yes before it runs the checks.")]
    if set(ended.values()) - {"success"}:
        return [Reason(WALLE, "A check on GitHub is red.")]
    if ended.keys() >= set(rules.workflows) and ended.keys() == latest.keys():
        return []
    return [Reason(GITHUB, "The checks on GitHub are not finished yet.")]
