from .. import report, rules
from ..outside.clone import THEIRS, Clone
from ..outside.github import SITE
from ..outside.guard import NAME
from ..outside.reader import NO_TIME

HIDDEN = {"title": "ein Titel", "files": NAME}


class Fork:
    def __init__(self, turn, slug, entry, facts):
        self.turn, self.slug, self.entry, self.facts = turn, slug, entry, facts
        self.label = entry.role if entry else slug.split("/")[1]
        self.owner = facts.owner
        self.link = SITE + slug
        self.memory = turn.journal.fork(slug)
        self.clone = Clone(turn.settings.folder / "clones", slug, facts)
        self.told, self.tasks, self.waiting, self.ready = [], [], [], []
        self.closed, self.merged = [], []
        self.clean, self.holding = {}, {}
        self.heads, self.home = {}, None
        self.sentences = {}
        self.ahead = self.behind = 0

    @property
    def main(self):
        return self.heads[self.facts.main]

    def refresh(self):
        self.clone.refresh()
        self.heads = self.clone.heads()
        self.home = self.clone.commit_of(self.entry.version) if self.entry else None
        pulls = self.turn.github.pulls_of(self.facts.original, self.owner)
        self.turn.count_opened(pulls)
        ended = [pull for pull in pulls if pull["state"] == "closed"]
        self.clone.fetch_pulls([pull["number"] for pull in ended])
        self.closed = [pull for pull in ended if not pull["pull_request"]["merged_at"]]
        self.merged = [pull["number"] for pull in ended if pull["pull_request"]["merged_at"]]

    def changes(self):
        """
        Returns:
            The name of every change, also when only the branch of this program is left of it.
        """
        sent = {name.removeprefix(rules.SENT) for name in self.heads if name.startswith(rules.SENT)}
        return sorted(sent | {name for name in self.heads if rules.is_change(name, self.facts.main)})

    def name_of(self, branch):
        """
        Args:
            branch: The branch of a change.

        Returns:
            What the second reader knows the change by, also after it was mended.
        """
        return f"{self.facts.original} {branch}"

    def line(self, text, **words):
        private = {key: name for key, name in HIDDEN.items() if key in words and self.turn.guard.texts([words[key]])}
        return report.line(self.label, text, words | private)

    def is_late(self, branch):
        """
        Args:
            branch: The branch of a change.

        Returns:
            Whether the last run had no time left to show it to the second reader.
        """
        return f"unread:{branch}:{NO_TIME}" in self.memory["told"]

    def say(self, text, **words):
        self.turn.say(self.line(text, **words))

    def once(self, key, text, **words):
        """
        Args:
            key: What the line is about; the same key is said once as long as it stays true.
            text: The line of the report.
            words: What is filled in.
        """
        self.told.append(key)
        if key not in self.memory["told"]:
            self.memory["told"].append(key)
            self.say(text, **words)

    def task(self, key, text, **words):
        self.tasks.append(self.line(text, **words))
        self.once(key, text, **words)

    def tell_unread(self, waiting):
        """
        Args:
            waiting: Why each change waits that the second reader has not let through.
        """
        for branch in self.changes():
            reason = waiting.get(self.name_of(branch))
            if reason:
                link = f"{self.link}/tree/{branch}"
                self.once(f"unread:{branch}:{reason}", report.UNREAD, branch=branch, reason=reason, link=link)

    def private(self, branch, head):
        """
        Args:
            branch: A branch, the one of walle or the one of this program.
            head: Its newest commit.

        Returns:
            Where they hold something private. What was clean by the list of this day is not searched twice, as long as
            the original still has what it had then.
        """
        key, mark = f"{branch.removeprefix(rules.SENT)} {head} {self.clone.known(THEIRS)}", self.turn.guard.mark()
        if self.memory["clean"].get(key) != mark:
            places = self.turn.guard.commits(self.clone, branch, head)
            if places:
                return places
        self.memory["clean"][key] = self.clean[key] = mark
        return []

    def calm(self, head, now):
        """
        Args:
            head: The newest commit of a change.
            now: The time of the question, read once for all of it.

        Returns:
            Since when it runs at home without a fault, None while its day is not over.
        """
        if not self.home or not self.clone.holds(self.home, head):
            return None
        happened = rules.events(self.turn.noted(), self.label, now)
        return rules.calm_since(rules.stay(happened, lambda event: self.held(event, head)), now)

    def held(self, event, head):
        key = (event.fork, event.commit, head)
        if key not in self.holding:
            commit = self.clone.commit_of(event.commit) if event.fork == self.slug else None
            self.holding[key] = commit is not None and self.clone.holds(commit, head)
        return self.holding[key]

    def measure(self):
        self.ahead = self.clone.count(self.home or self.main, "--not", THEIRS)
        self.behind = self.clone.count(THEIRS, "--not", self.main)

    def close(self):
        self.memory["told"] = sorted(set(self.told))
        self.memory["clean"] = self.clean
