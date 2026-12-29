import json
import re
import unicodedata

from . import rules
from .outside.guard import UNSEEN
from .record import write

TASK = "Aufgabe für walle: "
ORDER = re.compile(r"aufgabe\s+für\s+walle", re.IGNORECASE)
LONGEST_PLACES, LONGEST_HINT, MOST_HINTS = 3, 300, 10
STATE = {"forks", "ahead", "behind", "waiting", "tasks"}
LINK, UNSAFE = "link", re.compile(r"[\[\]()<>`„“”\x00-\x1f\x7f-\x9f\u200b-\u200f\u2028-\u202e\u2066-\u2069]")
NEWS_IN = "Die Neuerungen vom Original sind jetzt im Fork. {link}"
NEWS_TRIED = "die Neuerungen vom Original würden in einem eigenen Branch geprüft"
NEWS_UNCHECKED = TASK + "Die Neuerungen vom Original hat auf GitHub nichts geprüft. {link}"
WOULD_DELETE = "der Branch {branch} würde gelöscht"
TORN = TASK + "In {file} ist Zeile {number} beschädigt. Sie zählt als Fehler jeder Rolle, deren Tag beginnt damit neu."
NEWS_RED = TASK + "Mit den Neuerungen vom Original werden Prüfungen rot. {link}"
CONFLICT = TASK + "Original und Fork widersprechen sich. Bitte von Hand zusammenführen. {link}"
OPENED = "„{title}“ ist beim Original eingereicht und wartet auf dich. {link}"
LEAKED = TASK + "„{title}“ ist schon eingereicht und enthält jetzt etwas Privates, das öffentlich lesbar ist: {places}. {link}"
UNREAD_SENT = TASK + "„{title}“ ist schon eingereicht. Darin steht etwas, das kein Text ist, und niemand hat es angesehen: {places}. {link}"
WORKFLOW_SENT = TASK + "„{title}“ ist schon eingereicht und ändert jetzt Workflows ({files}). Bitte zurücknehmen. {link}"
WOULD_OPEN = "„{title}“ würde dem zweiten Leser gezeigt und erst nach seinem Ja beim Original eingereicht. {link}"
RETOLD = "„{title}“ würde dem zweiten Leser gezeigt, und erst nach seinem Ja käme der neue Commit zum Original. {link}"
UNREAD = "Der Branch {branch} wartet auf das Ja des zweiten Lesers. Er sagt: „{reason}“ {link}"
HINTS = "Der zweite Leser lässt den Branch {branch} gehen und merkt an: „{hints}“ {link}"
CLOSED = "„{title}“ wurde nicht übernommen und bleibt liegen. {link}"
MERGED = "„{title}“ ist übernommen und wartet auf die nächste Version des Originals. {link}"
LATE = TASK + "„{title}“ ist übernommen, aber der Branch hat neuere Commits. Sie brauchen einen eigenen Branch. {link}"
BACK = TASK + "Das Inventar nennt wieder das Original, Version {tag}. Bitte einmal deployen. {link}"
DELETED = "„{title}“ ist veröffentlicht, der Branch {branch} im Fork ist gelöscht. {link}"
LOST = TASK + "Das Inventar nennt den Commit {version}, den niemand mehr hat. {link}"
ODD_RELEASE = TASK + "Die Version {tag} des Originals hat einen Namen, der nicht ins Inventar passt. {link}"
MOVED = TASK + "„{title}“ ist eingereicht, aber jemand anders hat den Branch bewegt, und niemand hat den neuen Commit geprüft. {link}"
NO_COMMIT = TASK + "Das Inventar nennt {version}. Bei einem Fork muss dort ein ganzer Commit stehen. {link}"
GONE = TASK + "Den Fork gibt es nicht mehr. {link}"
REFUSED = TASK + "GitHub oder Git hat einen Schritt abgelehnt: {reason} {link}"
UNFIT = {
    rules.UNCHECKED: TASK + "Der Branch {branch} lief einen Tag zu Hause, aber GitHub Actions hat ihn nicht oder nicht ganz geprüft. {link}",
    rules.FAILED: TASK + "Der Branch {branch} lief einen Tag zu Hause, aber eine Prüfung ist rot. {link}",
    rules.WORKFLOW: TASK + "Der Branch {branch} ändert Workflows ({files}) und wird deshalb nicht eingereicht. {link}",
    rules.PRIVATE: TASK + "Der Branch {branch} enthält etwas Privates und wird nicht eingereicht. Im Fork ist es schon öffentlich: {places}. {link}",
    rules.TURNED_DOWN: TASK + "Der Branch {branch} enthält etwas aus „{title}“, das nicht übernommen wurde, und wird nicht eingereicht. {link}",
    rules.FAULTY: TASK + "Der zweite Leser hält den Branch {branch} auf. Er schreibt: „{hints}“ {link}",
}
LIMITED = "GitHub nimmt gerade keine Fragen mehr an. Der nächste Lauf macht weiter."
TURNED_AWAY = TASK + "GitHub lässt das Programm nicht hinein: {reason}"
CUT_OFF = "GitHub ist nicht erreichbar. Der nächste Lauf macht weiter."


def plain(word):
    seen = "".join(sign for sign in UNSEEN.sub("", word) if unicodedata.category(sign) != "Cf")
    return ORDER.sub("", UNSAFE.sub("", unicodedata.normalize("NFKC", seen)))


def harmless(word):
    """
    Args:
        word: What somebody on GitHub or a program wrote, such as a title or a reason.

    Returns:
        It without a sign that ends its quotation marks or makes a link, and without the words that make a task.
    """
    while (plainer := plain(word)) != word:
        word = plainer
    return word.replace("://", ": //")


def filled(text, words):
    """
    Args:
        text: The sentence.
        words: What is filled in. Only a link stays a link, everything else may come from strangers.
    """
    return text.format(**{key: word if key == LINK else harmless(word) for key, word in words.items()})


def line(label, text, words):
    return f"{label}: {filled(text, words)}"


def shortened(found, most):
    more = len(found) - most
    return "; ".join(found[:most]) + (f" und {more} weitere" if more > 0 else "")


def places(found):
    return shortened(found, LONGEST_PLACES)


def hints(findings):
    """
    Args:
        findings: What the second reader found, in the words of a model.

    Returns:
        Where it is and what he says about it, in one short line.
    """
    return shortened([f"{each['path']}:{each['line']} {each['wrong'][:LONGEST_HINT]}" for each in findings], MOST_HINTS)


def message(lines, dry):
    """
    Args:
        lines: What happened, one sentence each.
        dry: Whether it only would have happened.

    Returns:
        The message for the owner, empty when nothing happened.
    """
    if not lines:
        return "Upstream, Probelauf: Es gibt nichts zu tun." if dry else ""
    head = "Upstream, Probelauf, nichts wurde geändert:" if dry else "Upstream:"
    return "\n".join([head, *(f"- {line}" for line in lines)])


def save_state(folder, forks, troubles):
    """
    Args:
        folder: The folder of this program at home.
        forks: What the run found out about each fork.
        troubles: The tasks of forks it could not finish.
    """
    state = {
        "forks": len(forks),
        "ahead": sum(fork.ahead for fork in forks),
        "behind": sum(fork.behind for fork in forks),
        "waiting": sorted(link for fork in forks for link in fork.waiting),
        "tasks": sorted([*troubles, *(task for fork in forks for task in fork.tasks)]),
    }
    write(folder / "state.json", json.dumps(state, ensure_ascii=False, sort_keys=True) + "\n")
