import re
from datetime import datetime

from .. import inventory, report, rules
from ..outside.clone import COMMIT
from ..outside.github import GONE, SITE, GitHub
from ..outside.guard import Guard
from ..outside.reader import Reader
from ..outside.shell import CutOff, Limited, Refused, Stop, reason_of
from ..record import AT_HOME, DAMAGED, SEEN, Journal, note, noted
from ..settings import Mistake
from . import changes, finish, news
from .fork import Fork

ADDRESS = re.compile(r"(?:https://|ssh://git@|git@)github\.com[/:]", re.IGNORECASE)
HALTS = {Limited: report.LIMITED, CutOff: report.CUT_OFF, Refused: report.TURNED_AWAY}


class Turn:
    def __init__(self, settings, dry):
        self.settings, self.dry = settings, dry
        self.guard = Guard(settings.words)
        self.reader = Reader()
        self.github = GitHub(settings.folder, self.guard.texts)
        self.journal = Journal(settings.folder, dry)
        self.troubles, self.before, self.now = [], [], None

    def begin(self):
        self.now = self.github.clock()
        self.before = noted(self.settings.folder)
        opened = self.journal.data["opened"]
        self.journal.data["opened"] = {link: time for link, time in opened.items() if rules.lately([at(time)], self.now)}
        torn = [number for number, line in enumerate(self.before, 1) if line["what"] == DAMAGED]
        self.tell_once([report.TORN.format(file=self.settings.folder / AT_HOME, number=number) for number in torn])
        if not self.dry and rules.is_loose(self.before, self.now):
            note(self.settings.folder, [{"what": SEEN, "time": self.now.isoformat()}])

    def tell_once(self, tasks):
        """
        Args:
            tasks: What is damaged now. Each is told once as long as it stays so.
        """
        for task in tasks:
            if task not in self.journal.data["told"]:
                self.say(task)
        self.journal.data["told"] = tasks
        self.troubles += tasks

    def noted(self):
        """
        Returns:
            What happened at home until this run began, and every fault since then. What else ends meanwhile waits.
        """
        since = noted(self.settings.folder)[len(self.before) :]
        return [*self.before, *filter(rules.is_trouble, since)]

    def say(self, line):
        if line not in self.journal.data["outbox"]:
            self.journal.data["outbox"].append(line)

    def act(self, line, work):
        """
        Args:
            line: What the report says about it.
            work: What is done, and only planned in a dry run.
        """
        self.say(line)
        if self.dry:
            return
        self.journal.save()
        try:
            work()
        except (Refused, Stop):
            self.journal.data["outbox"].remove(line)
            raise

    def quietly(self, line, work):
        """
        Args:
            line: What a dry run says about it; a real run stays silent.
            work: What is done, and only planned in a dry run.
        """
        if self.dry:
            self.say(line)
        else:
            work()

    def count(self, link, time):
        self.journal.data["opened"][link] = time.isoformat()

    def count_opened(self, pulls):
        for pull in pulls:
            if rules.lately([at(pull["created_at"])], self.now):
                self.count(pull["html_url"], at(pull["created_at"]))

    def opened(self, now):
        """
        Args:
            now: What the clock of GitHub says at this question.

        Returns:
            How many pull requests count for the limit of a day.
        """
        return rules.lately(map(at, self.journal.data["opened"].values()), now)


def at(text):
    return datetime.fromisoformat(text)


def slug_of(url):
    """
    Args:
        url: Where a repository lies.

    Returns:
        Its owner and name in small letters, because GitHub does not tell capitals apart.
    """
    return ADDRESS.sub("", url).removesuffix("/").removesuffix(".git").lower()


def named(settings):
    """
    Args:
        settings: The settings of this program.

    Returns:
        The entry of the inventory per fork of walle's account.
    """
    found = {}
    for entry in inventory.read(settings.files):
        slug = slug_of(entry.url)
        if slug.split("/")[0] != settings.account.lower():
            continue
        if slug in found:
            raise Mistake(f"{entry.role} and {found[slug].role} name the same fork {slug}")
        found[slug] = entry
    return found


def visit(turn, slug, entry):
    """
    Args:
        turn: This run.
        slug: Owner and name of a fork.
        entry: What the inventory says about it, None when it names the original again.

    Returns:
        The fork with what is ready to be sent, None when there is no such fork.
    """
    memory = turn.journal.data["forks"]
    facts = turn.github.facts(slug)
    if facts is None:
        memory.pop(slug, None)
        return None
    fork = Fork(turn, slug, entry, facts)
    turn.journal.save()
    fork.refresh()
    if entry and not fork.home:
        text = report.LOST if COMMIT.fullmatch(entry.version) else report.NO_COMMIT
        fork.task(f"lost:{entry.version}", text, version=entry.version, link=fork.link)
    try:
        news.follow(fork)
    except Refused as error:
        reason = reason_of(error)
        fork.task(f"news-refused:{reason}", report.REFUSED, reason=reason, link=fork.link)
    finish.finish(fork, changes.look(fork))
    fork.measure()
    return fork


def refused(turn, slug, entry, error):
    """
    Args:
        turn: This run.
        slug: Owner and name of a fork.
        entry: What the inventory says about it.
        error: What GitHub or git answered.
    """
    memory = turn.journal.fork(slug)
    label = entry.role if entry else slug.split("/")[1]
    reason = reason_of(error)
    text = report.GONE if error.status == GONE else report.REFUSED
    line = report.line(label, text, {"reason": reason, "link": SITE + slug})
    turn.troubles.append(line)
    if line not in memory["told"]:
        memory["told"].append(line)
        turn.say(line)


def visit_all(turn):
    entries = named(turn.settings)
    forks = []
    for slug in sorted({*entries, *turn.journal.data["forks"]}):
        entry = entries.get(slug)
        try:
            forks.append(visit(turn, slug, entry))
        except Refused as error:
            refused(turn, slug, entry, error)
    return [fork for fork in forks if fork]


def is_sent(fork, branch, head, now):
    try:
        return changes.send(fork, branch, head, now)
    except Refused as error:
        link = f"{fork.link}/tree/{branch}"
        fork.task(f"refused:{branch}:{head}", report.REFUSED, reason=reason_of(error), link=link)
        return False


def urgent(ready):
    """
    Args:
        ready: Every change that may go, by role, start of the calm time and branch.

    Returns:
        Those the second reader had no time for in the last run, all when there is none.
    """
    return {key: each for key, each in ready.items() if each[0].is_late(key[2])} or ready


def send_all(turn, forks):
    """
    Args:
        turn: This run.
        forks: Every fork that was visited. One with an open pull request waits.
    """
    ready = {
        (fork.label, since, branch): (fork, head)
        for fork in forks
        if not fork.waiting
        for since, branch, head in fork.ready
    }
    while ready:
        now = turn.github.clock()
        pick = rules.next_one(urgent(ready), turn.opened(now))
        if pick is None:
            return
        fork, head = ready.pop(pick)
        role, _, branch = pick
        if is_sent(fork, branch, head, now):
            ready = {key: each for key, each in ready.items() if key[0] != role}
        turn.journal.save()


def take(settings, dry):
    """
    Args:
        settings: The settings of this program.
        dry: Whether it only says what it would do.

    Returns:
        The message for the owner and how to close the run once the message is out.
    """
    turn = Turn(settings, dry)
    data = turn.journal.data
    try:
        turn.begin()
        forks = visit_all(turn)
        send_all(turn, forks)
        waiting = {} if dry else turn.reader.waiting()
        for fork in forks:
            fork.tell_unread(waiting)
            fork.close()
        data["halt"] = ""
        if not dry:
            report.save_state(settings.folder, forks, turn.troubles)
    except (Stop, Refused) as end:
        if data["halt"] != type(end).__name__:
            turn.say(report.filled(HALTS[type(end)], {"reason": reason_of(end)}))
        data["halt"] = type(end).__name__
    lines, data["outbox"] = data["outbox"], []
    return report.message(lines, dry), turn.journal.save
