import re
from itertools import chain

from tests.setup.guides._markdown import PLACEHOLDER, VALUE
from tests.setup.guides._repository import as_pattern

ASSIGNMENT = rf"[A-Za-z_]\w*={VALUE}"
TARGET = r"[A-Za-z0-9](?:[\w.*…-]|<[^<>]*>)*(?![\w.*…{}<>/=:-])"
COMMAND = re.compile(
    rf"(?:^|[;&|>$`]\s*|\$\(|\b(?:sudo|time|then|do)\s+)"
    rf"(?P<before>(?:{ASSIGNMENT}\s+)*)make"
    rf"(?P<after>(?:\s+(?:-(?:j\s+)?\S+|{ASSIGNMENT}|{TARGET}))+)"
)
COMMENT = re.compile(r"(?:^|\s)#\s.*")
OTHER_MAKEFILE = re.compile(r"\s(?:-[Cf]|--directory|--file)")
WORD = re.compile(
    rf"(?P<name>[A-Za-z_]\w*)={VALUE}|(?P<option>-(?:j\s+)?\S+)|(?P<target>\S+)"
)


def names_given(words):
    """Args:
        words: the part of a make command before or behind the word make.

    Returns:
        The variables it sets, in their order.
    """
    return [word["name"] for word in WORD.finditer(words) if word["name"]]


def targets_like(repository, name):
    """Args:
        repository: the Repository.
        name: a target as a guide writes it, with * or a placeholder in it.

    Returns:
        The targets of the Makefile it stands for.
    """
    pattern = re.compile(as_pattern(PLACEHOLDER.sub("*", name)))
    return [target for target in repository.targets if pattern.fullmatch(target)]


def variable_problems(repository, command, target, reads):
    """Args:
        repository: the Repository.
        command: a match of COMMAND.
        target: the target its messages name.
        reads: every variable its targets read.

    Returns:
        What is wrong with the variables it gives them.
    """
    before, after = names_given(command["before"]), names_given(command["after"])
    return [
        f"make {target} does not read {name}"
        for name in before + after
        if name not in reads
    ] + [
        f"make {target} reads {name} only behind the target"
        for name in before
        if name in reads & repository.fixed_in_makefile
    ]


def command_problems(repository, command):
    """Args:
        repository: the Repository.
        command: a match of COMMAND.

    Returns:
        What is wrong with its targets and variables, nothing when it is for
        the Makefile of another folder.
    """
    named = [w["target"] for w in WORD.finditer(command["after"]) if w["target"]]
    if not named or OTHER_MAKEFILE.search(command["after"]):
        return []
    found = {name: targets_like(repository, name) for name in named}
    missing = [name for name in named if not found[name]]
    if missing:
        return [f"the Makefile has no target {name}" for name in missing]
    reads = set().union(*map(repository.read_by, chain(*found.values())))
    return variable_problems(repository, command, named[0], reads)


def wrong_commands(repository, guide):
    """Args:
        repository: the Repository.
        guide: a Guide.

    Returns:
        (line, message) for every make target that does not exist and every
        variable that its target does not read.
    """
    return [
        (line, problem)
        for line, text in guide.spans + guide.blocks
        for command in COMMAND.finditer(COMMENT.sub("", text))
        for problem in command_problems(repository, command)
    ]
