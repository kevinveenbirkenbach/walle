import argparse
import importlib
import json
import re
import sys
import time
import tomllib
from collections import Counter
from pathlib import Path

import deliveries
import explainer
import ledger as ledgers
import observations
import turns

SKILL = Path(__file__).resolve().parents[1]
MOST_TRIES = 3
SHORTEST = 6
MOST_LINES = 5


def read(path: Path) -> dict:
    return tomllib.loads(path.read_text(encoding="utf-8"))


def faults(settings: dict) -> list[str]:
    found = [f"action {watch['action']} is unknown" for watch in settings["watch"] if watch["action"] not in ACTIONS]
    if not Path(settings["private_words"]).is_file():
        found.append(f"{settings['private_words']} is missing")
    return found + ["a hashtag is missing or wrong" for watch in settings["watch"] if not re.fullmatch(r"\w+", watch["tag"])]


def private_hits(path: Path):
    """Returns:
        What gives the private words in a text. The program ends when the list is empty.
    """
    guard = importlib.import_module("private_words")
    return guard.Reader(guard.load_words(path)).hits


class Hands:
    def __init__(self, ledger, limits: dict, now: int, publish: bool) -> None:
        self.publish = publish
        self.omitted = 0
        self.ledger, self.limits, self.now = ledger, limits, now

    def gallery(self, entry: dict) -> None:
        entry["publish"] = self.publish
        counts = self.ledger.today(self.now)
        if observations.triage.category(entry["text"]) == "spam":
            counts["dropped"] += 1
        elif turns.take_in(self.ledger, entry, self.limits, self.now):
            counts["questions"] += 1

    def report(self, entry: dict) -> None:
        self.ledger.today(self.now)["reports"] += 1
        if len(self.ledger.lines) < MOST_LINES:
            self.ledger.lines.append(f"#{entry['tag']}: https://{observations.HOST}/web/statuses/{entry['reply_to']}")
        else:
            self.omitted += 1


ACTIONS = {"gallery": Hands.gallery, "report": Hands.report}


def observe(ledger, settings: dict, now: int) -> None:
    longest = settings["limits"]["max_wait_hours"] * ledgers.HOUR
    hands = Hands(ledger, settings["limits"], now, settings["publish"])
    for watch in settings["watch"]:
        try:
            found = observations.look(ledger, watch, longest, now)
        except (OSError, ValueError, KeyError, TypeError) as error:
            text = f"⚠️ #{watch['tag']} ist nicht lesbar ({type(error).__name__})."
            ledger.tell(f"read {watch['tag']}", text, now)
            continue
        for entry in found:
            ACTIONS[watch["action"]](hands, entry)
    if hands.omitted:
        ledger.lines.append(f"{hands.omitted} weitere Beiträge nicht angezeigt.")


def refuse(ledger, entry: dict, reason: str, now: int) -> None:
    status = "dropped" if reason == "spam" else "ready"
    entry.update(kind="refusal", reason=reason, status=status, text="", closed=now)
    ledger.today(now)["dropped" if reason == "spam" else "refused"] += 1


def prepare(ledger, entry: dict, verdict: dict, texts: dict, now: int) -> None:
    """Args:
        ledger: the ledger.
        entry: the question.
        verdict: the checked answer of the model.
        texts: texts.toml.
        now: the time of this run.

    Raises:
        Unfit: a text is too long for its card.
    """
    spoken, title = deliveries.words(texts, verdict["language"]), verdict["title"]
    cover = {"head": title, "text": spoken["cover"], "alt": f"{title}. {spoken['cover']} {spoken['sign']}."}
    folder = ledger.folder(entry)
    cards = importlib.import_module("painter").draw(folder, entry["id"], [cover, *verdict["cards"]], spoken["sign"])
    (folder / "caption.txt").write_text(f"{title}\n\n{spoken['caption']}", encoding="utf-8")
    entry.update(kind="gallery", status="ready", text="", closed=now, cards=cards, language=verdict["language"])
    entry["visible"] = [spoken["sign"], *(part for card in [cover, *verdict["cards"]] for part in card.values())]
    ledger.today(now)["galleries"] += 1


def answer(ledger, entry: dict, settings: dict, texts: dict, now: int) -> None:
    hits = private_hits(Path(settings["private_words"]))
    if len(entry["text"]) < SHORTEST or hits(entry["text"]):
        refuse(ledger, entry, "unclear", now)
        return
    if entry["tries"] >= MOST_TRIES:
        refuse(ledger, entry, "failed", now)
        return
    if ledger.today(now)["calls"] >= settings["limits"]["calls_per_day"]:
        return
    ledger.today(now)["calls"] += 1
    entry["tries"] += 1
    ledger.save()
    most = settings["limits"]["max_pictures"] - 1
    try:
        raw = explainer.ask(settings["model"], entry["text"], most)
    except (OSError, ValueError, KeyError, IndexError, TypeError) as error:
        ledger.tell("model", f"⚠️ Fragen-Galerie: Das Modell antwortet nicht ({type(error).__name__}).", now)
        return
    try:
        verdict = explainer.checked(raw, hits, most)
        if verdict["allowed"]:
            prepare(ledger, entry, verdict, texts, now)
        else:
            refuse(ledger, entry, verdict["reason"], now)
    except ValueError:
        ledger.today(now)["invalid"] += 1


def watch_step(ledger, settings: dict, texts: dict, now: int) -> None:
    observe(ledger, settings, now)
    if not settings["publish"]:
        for entry in ledger.entries("waiting", "ready"):
            entry["publish"] = False
    turns.expire(ledger, settings["limits"], now)
    ledger.save()
    line = turns.ordered(ledger, settings["limits"], now)
    if line and turns.may_draft(ledger, settings["limits"], now):
        answer(ledger, line[0], settings, texts, now)


def post_step(ledger, settings: dict, texts: dict, now: int) -> None:
    turns.expire(ledger, settings["limits"], now)
    deliveries.step(ledger, settings, texts, now, private_hits(Path(settings["private_words"])))


def show(ledger) -> None:
    states = Counter(entry["status"] for entry in ledger.state["items"].values())
    print(json.dumps({"items": states, "days": ledger.state["days"]}, indent=1, sort_keys=True))


def run(command: str, settings: dict, home: Path, now: int) -> list[str]:
    """Args:
        command: watch or post.
        settings: settings.toml.
        home: the private folder.
        now: the time of this run.

    Returns:
        Lines for the operator, without a word of a stranger.
    """
    texts = read(SKILL / "texts.toml")
    with ledgers.opened(home) as ledger:
        ledger.tidy(now)
        if settings["enabled"]:
            {"watch": watch_step, "post": post_step}[command](ledger, settings, texts, now)
        ledger.tidy(now)
        ledger.save()
        return ledger.lines


def active(settings: dict, home: Path) -> bool:
    if not settings["enabled"]:
        return (home / "state.json").exists()
    wrong = faults(settings)
    if wrong:
        sys.exit("; ".join(wrong))
    return True


def main(argv: list[str], path: Path, home: Path) -> int:
    parser = argparse.ArgumentParser(prog="hashtag_watch.py")
    parser.add_argument("command", choices=("watch", "post", "show"))
    command, settings, lines = parser.parse_args(argv).command, read(path), []
    try:
        if command == "show":
            with ledgers.opened(home) as ledger:
                show(ledger)
            return 0
        if active(settings, home):
            lines = run(command, settings, home, int(time.time()))
    except ledgers.Busy:
        lines = []
    print("\n".join(lines) if lines else json.dumps({"wakeAgent": False}))
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:], SKILL / "settings.toml", ledgers.HOME))
