import argparse
import json
import re
import subprocess
import sys
import time
import tomllib
from pathlib import Path
from typing import NamedTuple
from urllib.parse import urlsplit

sys.path.insert(0, str(Path(__file__).resolve().parent))

import servers
from findings import DAY, SLACK, Finding, judged, leaked, silent

SETTINGS = Path(__file__).resolve().parents[1] / "copies.toml"
WEEK = 7 * DAY - SLACK
REASONS = ("exceptions", "harmless")
EMPTY = "e69de29bb2d1d6434b8b29ae775ad8c2e48c5391"


class Refusal(Exception):
    pass


class Look(NamedTuple):
    settings: dict
    copies: str
    private: dict
    memory: dict
    now: int

    def account(self):
        """
        Returns:
            Its repositories, each with whether it is a fork, and a finding when the list of them did not come.
        """
        name = self.settings["account"]
        record = self.memory.setdefault(name, {})
        try:
            found = servers.listed(self.settings["interface"], name)
        except servers.Silent:
            return {}, [silent(name, record, self.now, "the list of its repositories")]
        record.clear()
        if found is None:
            return {}, [Finding("red", name, "gone", "the account is gone")]
        return {f"{name}/{each.name}": each.fork for each in found}, []

    def copy(self, name):
        """
        Args:
            name: a repository.

        Returns:
            The finding about its copy.
        """
        short = name.partition("/")[2]
        if name in self.settings["also"]:
            short = self.settings["also"][name]
        elif short in self.settings["exceptions"]:
            return Finding("except", name, "except", self.settings["exceptions"][short])
        addresses = f"{self.settings['original']}/{name}", f"{self.copies}/{short}"
        return judged(name, addresses, self.memory.setdefault(name, {}), self.now)

    def leaks(self, name, whole):
        """
        Args:
            name: a repository.
            whole: whether its history is searched too.

        Returns:
            A finding when private files lie there or nobody could look, else none.
        """
        record = self.memory.setdefault(name, {}).setdefault("search", {})
        record["now"] = self.now
        return leaked(name, f"{self.settings['original']}/{name}", whole, self.private, record)

    def findings(self):
        """
        Returns:
            One finding per repository, one more where private files lie, and one for the account when its list did
            not come.
        """
        public, found = self.account()
        public |= dict.fromkeys(self.settings["also"], False)
        known = {name for name in self.memory if "/" in name}
        found += [self.copy(name) for name in sorted(known | set(public))]
        searched = public if self.private else {}
        return found + [each for name in sorted(searched) for each in self.leaks(name, not searched[name])]


def asked(folder, *words):
    """
    Args:
        folder: a private repository on this computer.
        words: what git is asked there.

    Returns:
        The whole answer.

    Raises:
        Refusal: git gave none, or only a part of it.
    """
    command = ["git", "-C", str(folder), *words]
    done = subprocess.run(command, capture_output=True, text=True, check=False, env=servers.environment())
    if done.returncode or not done.stdout:
        raise Refusal(f"{folder} is no whole Git repository with a commit, so nobody can look for its files")
    return done.stdout


def private_files(folders, harmless):
    """
    Args:
        folders: private repositories on this computer.
        harmless: names of files that look the same everywhere.

    Returns:
        The path of every other file they ever held, by its fingerprint.

    Raises:
        Refusal: one of them cannot be read, or holds only the end of its history.
    """
    found = {}
    for folder in folders:
        listing = asked(folder, "rev-list", "--objects", "--filter=object:type=blob", "--all")
        if asked(folder, "rev-parse", "--is-shallow-repository").strip() != "false":
            raise Refusal(f"{folder} holds only the end of its history; run git fetch --unshallow there first")
        entries = (line.partition(" ") for line in listing.splitlines())
        found |= {mark: path for mark, _, path in entries if path and mark != EMPTY and Path(path).name not in harmless}
    return found


def still_open(findings, before, searched):
    """
    Args:
        findings: those of this look.
        before: what the owner heard last.
        searched: whether this look searched for private files.

    Returns:
        What of it nobody could look at this time, or is not in order yet.
    """
    unclear = {each.name.partition(" ")[0] for each in findings if each.kind == "silent" or each.colour == "behind"}
    left_out = {each for each in before if each.endswith(" leak") and not searched}
    return left_out | {each for each in before if unclear & {each.partition(" ")[0], each.partition("/")[0]}}


def news(findings, told, now, searched):
    """
    Args:
        findings: those of this look.
        told: what the owner heard last and when, and whether he waits to hear that all is well; brought up to date.
        now: seconds since 1970.
        searched: whether this look searched for private files.

    Returns:
        What the owner hears now: a new red at once, the same again after a week, and once that all is well.
    """
    red = {f"{each.name} {each.kind}": line(each) for each in findings if each.colour == "red"}
    before = set(told.get("red", []))
    waiting = still_open(findings, before, searched)
    told["red"] = sorted(waiting | set(red))
    if set(red) - before or (red and now - told["at"] >= WEEK):
        told |= {"at": now, "waits": True}
        return list(red.values())
    if told["red"] or not told.get("waits") or any(each.colour not in ("green", "except") for each in findings):
        return []
    told["waits"] = False
    return ["All copies are in order again."]


def line(finding):
    return f"{finding.colour:<8} {finding.name}: {finding.text}"


def read_settings(path):
    """
    Args:
        path: copies.toml.

    Returns:
        What it says.

    Raises:
        Refusal: something is missing or has the wrong kind.
    """
    settings = tomllib.loads(path.read_text(encoding="utf-8"))
    kinds = {"original": str, "interface": str, "account": str, "also": dict, "exceptions": dict, "harmless": dict}
    for name, kind in kinds.items():
        if not settings.get(name) and kind is str or not isinstance(settings.get(name), kind):
            raise Refusal(f"{path} says nothing usable about {name}")
    if not all(isinstance(reason, str) and reason.strip() for name in REASONS for reason in settings[name].values()):
        raise Refusal(f"{path} holds an entry without a reason under {' or '.join(REASONS)}")
    return settings


def read_memory(path):
    try:
        memory = json.loads(path.read_text(encoding="utf-8"))
    except FileNotFoundError:
        return {"repositories": {}, "told": {}}
    except (OSError, ValueError):
        memory = None
    if isinstance(memory, dict) and memory.keys() == {"repositories", "told"}:
        return memory
    raise Refusal(f"{path} is damaged, so nobody knows which commits were there; look at both servers and then delete it")


def write_memory(path, memory):
    path.parent.mkdir(parents=True, exist_ok=True)
    temporary = path.with_suffix(".tmp")
    temporary.write_text(json.dumps(memory, indent=1, sort_keys=True), encoding="utf-8")
    temporary.replace(path)


def address(text, original):
    """
    Args:
        text: address below which the copies lie.
        original: address of the server where the repositories are made.

    Returns:
        The same without a slash at its end.

    Raises:
        Refusal: it is none, a key stands in it, or it is the server where the repositories are made.
    """
    parts = urlsplit(text)
    if "@" in parts.netloc:
        raise Refusal("the address of the copies holds a login; the check needs none, leave it out")
    if parts.scheme not in ("http", "https") or not re.fullmatch(r"/[\w.-]+/?", parts.path) or parts.query or parts.fragment:
        raise Refusal("COPIES is missing or no address such as https://git.example.org/walle")
    if parts.netloc.casefold() == urlsplit(original).netloc.casefold():
        raise Refusal("COPIES names the server where the repositories are made; a copy lies on another one")
    return text.rstrip("/")


def main(argv):
    """
    Args:
        argv: the options.

    Returns:
        1 when a repository is red or nothing could be checked. With --news a red repository is told and counts as done.
    """
    parser = argparse.ArgumentParser(allow_abbrev=False)
    parser.add_argument("--copies", required=True, help="address below which the copies lie")
    parser.add_argument("--memory", required=True, type=Path, help="file that keeps what the last look saw")
    parser.add_argument("--private", action="append", default=[], type=Path, help="folder of a private repository whose files may lie nowhere else")
    parser.add_argument("--accept", default="", help="repository whose present state counts as good from now on")
    parser.add_argument("--news", action="store_true", help="print only what the owner has not heard yet")
    args = parser.parse_args(argv)
    try:
        settings, memory = read_settings(SETTINGS), read_memory(args.memory)
        copies = address(args.copies, settings["original"])
        if args.accept and memory["repositories"].pop(args.accept, None) is None:
            raise Refusal(f"nothing is remembered about {args.accept}; write it as the check prints it")
        private = private_files(args.private, settings["harmless"])
    except Refusal as refusal:
        sys.stderr.write(f"FAIL: {refusal}\n")
        return 1
    now = int(time.time())
    findings = Look(settings, copies, private, memory["repositories"], now).findings()
    said = news(findings, memory["told"], now, bool(private)) if args.news else [line(each) for each in findings]
    write_memory(args.memory, memory)
    print(*said, sep="\n", end="\n" if said else "")
    return int(not args.news and any(each.colour == "red" for each in findings))


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
