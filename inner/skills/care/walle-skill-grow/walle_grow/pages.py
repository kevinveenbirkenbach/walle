import re
from pathlib import PurePosixPath

FENCE = "---"
SIMPLE = re.compile(r" .*|[a-z][a-z_-]*:( .*)?")
SKILL = "SKILL.md"
SKILLS = "inner/skills"


def is_plain(line):
    """Args:
        line: a line in the head of a page.

    Returns:
        Whether every program reads the same key there, or that it goes on with the line before.
    """
    return line.isprintable() and SIMPLE.fullmatch(line) is not None


def said_name(text):
    """Args:
        text: page of a skill.

    Returns:
        The name in the first line of its head, or "" when a program could read another one there.
    """
    head, fence, _ = text.partition(f"\n{FENCE}\n")
    first, *lines = head.split("\n")
    if first != FENCE or not fence or not all(is_plain(line) for line in lines):
        return ""
    keys = [line.partition(":")[0].strip(" \"'") for line in lines]
    if keys.count("name") != 1 or any(line.startswith(" ") for line in lines[1:2]):
        return ""
    return lines[0].removeprefix("name: ").strip()


def head_text(git, page, blob, rules):
    """Args:
        git: repository that holds the page.
        page: path of a new or changed page of a skill.
        blob: name of its content.
        rules: the owner's rules.

    Returns:
        Why its name keeps the pull request waiting, or "".
    """
    folder = page.parent.name
    name = said_name(git.raw("cat-file", "blob", blob).decode("utf-8", errors="replace"))
    if page.name == SKILL and name == folder and rules.skill_name.fullmatch(folder):
        return ""
    return f"{page} needs a plain head. Its first line is a name like walle-thing-action, the same as its folder."


def removed(heads):
    """Args:
        heads: pages of skills with what changes in them.

    Returns:
        Why a skill that goes away keeps the pull request waiting. One that only moves does not go away.
    """
    named = {page.parent.name for page, each in heads if each.new}
    gone = {page.parent.name for page, each in heads if each.new is None}
    return [f"It removes the skill {name}." for name in sorted(gone - named)]


def strays(tree):
    """Args:
        tree: every file of a live state.

    Returns:
        Pages below the skills that lie in no skill, so that Hermes would take each for one.
    """
    pages = [PurePosixPath(path) for path in tree if path.startswith(f"{SKILLS}/") and path.lower().endswith(".md")]
    homes = {page.parent for page in pages if page.name.lower() == SKILL.lower()}
    return {str(page) for page in pages if homes.isdisjoint(page.parents)}


def page_texts(git, found, rules):
    """Args:
        git: repository that holds the files.
        found: every file the pull request changes.
        rules: the owner's rules.

    Returns:
        Why a page below the skills keeps the pull request waiting.
    """
    pages = [(PurePosixPath(each.path), each) for each in found if each.path.startswith(f"{SKILLS}/")]
    heads = [(page, each) for page, each in pages if page.name.lower() == SKILL.lower()]
    texts = [head_text(git, page, each.new.blob, rules) for page, each in heads if each.new]
    return [*filter(None, texts), *removed(heads)]
