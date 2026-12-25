import time
from dataclasses import dataclass, replace

from walle_grow.judge import GITHUB, OWNER, WALLE, Reason
from walle_grow.look import CONFLICT, changes_of
from walle_grow.state import State, assemble

DAY = 86400
ILL = "He fell ill when only this was new. It is tried again when it changes."
SINGLE = "He fell ill when several things were new at once. Now they come one by one."


@dataclass(frozen=True)
class Plan:
    """Args:
        public: the live state everybody can work out, which the branch of the fork has to hold.
        whole: the live state he should have in the end.
        next: the one the box takes now.
        waiting: each pull request that waits with its reasons, also when he keeps an older version of it.
        leaves: whether something has to leave him that the owner did not merge.
        note: what the owner may want to know about it, or "".
    """

    public: State
    whole: State
    next: State
    waiting: tuple
    leaves: bool
    note: str


def pulls_of(state):
    """Args:
        state: a live state.

    Returns:
        Number, commit and title of each pull request in it.
    """
    return [[pull.number, pull.head, pull.title] for pull in state.joined]


def brings(state, live):
    """Args:
        state: a live state.
        live: the pull requests he has.

    Returns:
        Those in it that he does not have yet. Without one the owner merged or closed something, and nobody else has a
        say in that.
    """
    there = [pull[:2] for pull in live]
    return [pull for pull in pulls_of(state) if pull[:2] not in there]


def lasts(since, seconds):
    """Args:
        since: Unix time when something began, 0 for never.
        seconds: how long it goes on.

    Returns:
        Whether it still does. A moment that is yet to come was written by a clock that ran ahead, so it does not count.
    """
    return 0 <= time.time() - since < seconds


def is_bad(store, main):
    """Args:
        store: the memory of this program.
        main: newest commit of the owner's main.

    Returns:
        Whether it made him ill alone within the last day. After that it gets another try, because the fault can have
        been the minute and not the main.
    """
    return main == store["suspect"]["main"] and lasts(store["suspect"]["at"], DAY)


def to_blame(store, trial):
    """Args:
        store: the memory of this program.
        trial: what he was not well with; he is well again without it.

    Returns:
        What changes in the memory. One pull request that was new alone made him ill; several come one by one. Without a
        new one nothing speaks against what he had, so it comes back at once. A new main of the owner is suspected, since
        now when nothing else was with it, and more than once in a row when an earlier one never got well.
    """
    fresh, before, news = [pull[:2] for pull in trial["fresh"]], store["suspect"], {}
    if fresh:
        name = "failed" if len(fresh) == 1 and not trial["main_is_new"] else "single"
        news[name] = [*store[name], *(pull for pull in fresh if pull not in store[name])]
    if trial["main_is_new"]:
        again = before["again"] or before["main"] not in ("", trial["main"])
        news["suspect"] = {"main": trial["main"], "at": 0 if trial["pulls"] else time.time(), "alone": not fresh, "again": again}
    return news


def new_ones(store, looked):
    """Args:
        store: the memory of this program.
        looked: every open pull request with the files it changes, and why it waits when it does.

    Returns:
        Number and newest commit of each that passes and that he does not have.
    """
    there = [pull[:2] for pull in store["live"]]
    return [[pull.number, pull.head] for pull, _, why in looked if not why and [pull.number, pull.head] not in there]


def in_line(store, state, looked):
    """Args:
        store: the memory of this program.
        state: what he would have if everything came at once.
        looked: every open pull request with the files it changes, and why it waits when it does.

    Returns:
        Why something waits for its turn, by its number and newest commit. When several things were new and he fell ill,
        the owner's main comes first, without what was new and then without what he had, and after it one pull request at
        a time, so that an illness blames one.
    """
    new, suspect, is_new = new_ones(store, looked), store["suspect"], store["main"] != state.main
    if is_new and (suspect["again"] or suspect["main"] == state.main):
        return held([*new, *(store["live"] if suspect["alone"] else [])], GITHUB, SINGLE)
    fresh = brings(state, store["live"])
    if all(pull[:2] not in store["single"] for pull in fresh):
        return {}
    return held(new if is_new else [pull for pull in new if pull != fresh[0][:2]], GITHUB, SINGLE)


def held(pulls, who, text):
    """Args:
        pulls: number and commit of pull requests, and maybe more.
        who: whose turn it is.
        text: why.

    Returns:
        Why each of them stays out, by its number and commit.
    """
    return {tuple(pull[:2]): [Reason(who, text)] for pull in pulls}


def kept_out(store, looked, late, back):
    """Args:
        store: the memory of this program.
        looked: every open pull request with the files it changes, and why it waits when it does.
        late: why nothing new comes now, or "".
        back: why a pull request brings back what the owner closed, by its number and newest commit.

    Returns:
        Why a pull request stays out although it passes, by its number and newest commit.
    """
    new = new_ones(store, looked) if late else []
    return held(new, GITHUB, late) | held(store["failed"], WALLE, ILL) | back


def passing(waits, facts, looked):
    """Args:
        waits: since when anything of one waits, by its number as the store holds it.
        facts: everything the live state depends on.
        looked: every open pull request in the version that may join, with why it waits.

    Returns:
        The numbers of those that he may have, or that the owner merged and did not undo. And those of them that he may
        keep as he has them, because GitHub has settled that commit or its day is not over.
    """
    over = {pull.number for pull, _, reasons in facts.stays if reasons and not lasts(waits[str(pull.number)], DAY)}
    merged = {pull.number for pull in facts.own if pull.state == "merged"} - facts.gone
    fine = merged | {pull.number for pull, _, why in looked if not why and (pull.number, pull.head) not in facts.back}
    return fine, fine - over


def is_late(reasons, own, back, since):
    """Args:
        reasons: why the newest commit of a pull request waits, whoever looks.
        own: why the commit he has waits for GitHub itself.
        back: why the newest one stays out although it passes.
        since: Unix time when he began to have what GitHub has not settled.

    Returns:
        Whether he keeps the one he has meanwhile: while GitHub checks or cannot merge the newest one, or checks his own
        once more, for a day at most, and as long as only this program holds the newest one back.
    """
    unsettled = [*reasons, *own]
    if any(reason.who != GITHUB and reason != CONFLICT for reason in unsettled) or (unsettled and not lasts(since, DAY)):
        return False
    return bool(reasons) or (bool(back) and all(reason.who != OWNER for reason in back))


def behind(waits, live, looked, own):
    """Args:
        waits: since when he has what GitHub has not settled, or an older version, by the number of the pull request, as
            the store holds it.
        live: the commit he has, by the number of its pull request.
        looked: every open pull request with its newest commit.
        own: why the commit he has waits for GitHub itself, by its number.

    Returns:
        The same for now. A moment that is yet to come counts as now, and so does each one while nothing but this program
        holds a newer version back, because the day is for GitHub. It goes on as long as he has the pull request and
        anything of it waits, for whatever reason, so that nobody can begin it anew.
    """
    now, found = time.time(), unseen(waits, live, looked)
    for pull, _, reasons in looked:
        name, waiting = str(pull.number), reasons or own.get(pull.number)
        if pull.number in live and (waiting or live[pull.number] != pull.head):
            found[name] = min(waits[name], now) if waiting and name in waits else now
    return found


def unseen(waits, live, looked):
    """Args:
        waits: since when anything of one waits, by its number as the store holds it.
        live: the commit he has, by the number of its pull request.
        looked: every open pull request with its newest commit.

    Returns:
        The same for those he has that are closed or go to another branch now, because they can come back.
    """
    away = live.keys() - {pull.number for pull, _, _ in looked}
    return {name: since for name, since in waits.items() if int(name) in away}


def newer_ones(looked, had, waits, apart):
    """Args:
        looked: every open pull request with its newest commit.
        had: each one he has and may keep, by its number, at the commit he has, with why that waits for GitHub itself.
        waits: since when anything of one waits, by its number as the store holds it.
        apart: why a pull request stays out although it passes, by its number and newest commit.

    Returns:
        The newest commit of each one that he keeps as he has it, with why the newest one waits, by its number.
    """
    found = {}
    for pull, _, reasons in looked:
        since, back = waits.get(str(pull.number)), apart.get((pull.number, pull.head), [])
        if since is not None and pull.number in had and is_late(reasons, had[pull.number][2], back, since):
            found[pull.number] = (pull, tuple(reasons or back))
    return found


def with_older(store, facts, apart):
    """Args:
        store: the memory of this program.
        facts: everything the live state depends on.
        apart: why a pull request stays out although it passes, by its number and newest commit.

    Returns:
        Every open pull request as looked at, but as he has it for one whose newest commit is late. And those
        newest ones, with their reasons.
    """
    had = {row[0].number: row for row in facts.stays if row[0].state == "open"}
    live = {number: head for number, head, _ in store["live"]}
    store.keep(waits=behind(store["waits"], live, facts.looked, {number: row[2] for number, row in had.items()}))
    late = newer_ones(facts.looked, had, store["waits"], apart)
    looked = tuple((*had[row[0].number][:2], []) if row[0].number in late else row for row in facts.looked)
    return looked, tuple(late.values())


def smaller(git, main, facts, fine):
    """Args:
        git: repository of the Pi.
        main: the last good main of the owner.
        facts: everything the live state depends on.
        fine: numbers of the pull requests that may stay.

    Returns:
        The last good main with what he has and may keep, and nothing else. What does not start from that main stays out.
    """
    rest = [(pull, changes_of(git, main, pull.head), []) for pull, _, _ in facts.stays if pull.number in fine]
    return assemble(git, replace(facts, main=main, looked=tuple(row for row in rest if row[1] is not None)), {})
