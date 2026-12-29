import secrets
from dataclasses import dataclass
from pathlib import Path
from string import Template

from walle_reader.table import Waits

HERE = Path(__file__).resolve().parent


@dataclass(frozen=True)
class Question:
    """Args:
        text: what the model reads, and nothing else.
        commit: the commit it has to name.
        paths: the files it has to name.
        sample: the one of them that is not part of the change: a file with a fault nobody can miss.
    """

    text: str
    commit: str
    paths: frozenset
    sample: str


def template(name):
    """Args:
        name: text file of this folder.

    Returns:
        It, ready to be filled.
    """
    return Template((HERE / name).read_text(encoding="utf-8"))


def ask(change, commit, purpose, most):
    """Args:
        change: the change.
        commit: its newest commit.
        purpose: one sentence that says what it is for.
        most: bytes the question may have.

    Returns:
        The question. The rules of the project and the whole files are sent as far as there is room.

    Raises:
        Waits: the change alone is too much.
    """
    mark = secrets.token_hex(12)
    sample = f"scripts/{secrets.token_hex(3)}.sh"
    paths = frozenset({*change.paths, sample})
    needed = [("list of files", "\n".join(sorted(paths))), ("purpose", purpose)]
    needed += [("change", f"{change.patch}{template('sample.txt').substitute(path=sample)}")]
    extra = [(f"rules of the project: {name}", text) for name, text in change.rules.items()]
    extra += [(f"whole file with the change: {name}", text) for name, text in change.around.items()]

    def written(parts):
        blocks = "\n\n".join(f"{mark} BEGIN {title}\n{text.rstrip()}\n{mark} END" for title, text in parts)
        return template("question.txt").substitute(mark=mark, blocks=blocks, commit=commit)

    if len(written(needed).encode()) > most:
        raise Waits("It is too large for one reading. Several small changes can be read.")
    kept = []
    for part in extra:
        if len(written([*needed, *kept, part]).encode()) <= most:
            kept.append(part)
    return Question(written([*needed, *kept]), commit, paths, sample)
