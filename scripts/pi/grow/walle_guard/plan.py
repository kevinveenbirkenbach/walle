import time
from dataclasses import dataclass, replace

from walle_grow.judge import GITHUB, OWNER, WALLE, Reason
from walle_grow.look import CONFLICT, changes_of
from walle_grow.state import State, assemble

from walle_guard.box import INNER
from walle_guard.words import row_of

DAY = 86400
ILL = "He fell ill when only this was new. It is tried again when it changes."
AGAIN = "He fell ill when only this was new, while others still waited. It gets one more try when another one came that it may need, or when it changes."
SINGLE = "He fell ill when several things were new at once. Now they come in parts, so that the one at fault shows."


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


def moves(git, before, main):
    """Args:
        git: repository of the Pi.
        before: the main of the owner he is well with.
        main: another commit of it.

    Returns:
        Whether that one gives him other rules or skills. One that only changes something else cannot make him ill, so it
        takes no turn and no blame.
    """
    return before != main and git.named(f"{before}:{INNER}") != git.named(f"{main}:{INNER}")


def lasts(since, seconds):
    """Args:
        since: Unix time when something began, 0 for never.
        seconds: how long it goes on.

    Returns:
        Whether it still does. A moment that is yet to come was written by a clock that ran ahead, so it does not count.
    """
    return 0 <= time.time() - since < seconds


def follow(git, store, main):
    """Args:
        git: repository of the Pi.
        store: the memory of this program.
        main: newest commit of the owner's main.

    Returns:
        Nothing. When it changes nothing of him since the one that made him ill, it is still the same one for him, and the
        suspicion moves on to it.
    """
    suspect = store["suspect"]
    if suspect["main"] not in ("", main) and not moves(git, suspect["main"], main):
        store.keep(suspect=suspect | {"main": main})


def is_bad(store, main):
    """Args:
        store: the memory of this program.
        main: newest commit of the owner's main.

    Returns:
        Whether it made him ill alone within the last day. After that it gets another try, because the fault can have
        been the minute and not the main.
    """
    return main == store["suspect"]["main"] and lasts(store["suspect"]["at"], DAY)


def without(pulls, others):
    """Args:
        pulls: pull requests.
        others: more of them.

    Returns:
        Those that are not among the others.
    """
    return [pull for pull in pulls if pull not in others]


def common(pulls, others):
    """Args:
        pulls: pull requests.
        others: more of them.

    Returns:
        Those that are among the others, too.
    """
    return [pull for pull in pulls if pull in others]


def to_blame(store, trial):
    """Args:
        store: the memory of this program.
        trial: what he was not well with; he is well again without it.

    Returns:
        What changes in the memory. Without a new pull request nothing speaks against what he had, so it comes back at
        once. A new main of the owner is suspected, since now when nothing else was with it, and more than once in a row
        when an earlier one never got well.
    """
    fresh, before = [pull[:2] for pull in trial["fresh"]], store["suspect"]
    if not trial["main_is_new"]:
        return pulls_to_blame(store, fresh)
    again = before["again"] or before["main"] not in ("", trial["main"])
    suspect = {"main": trial["main"], "at": 0 if trial["pulls"] else time.time(), "alone": not fresh, "again": again}
    return {"suspect": suspect} | ({"single": fresh} if fresh else {})


def pulls_to_blame(store, fresh):
    """Args:
        store: the memory of this program.
        fresh: number and commit of what was new when he fell ill, while the main was not.

    Returns:
        What changes in the memory. One that was new alone made him ill, but while others still wait it can need one of
        them, so it gets one more try when one of them came. When nothing else waits, that cannot happen any more, so it
        stays out, and so does each one before it that still hoped. Several come in parts.
    """
    if len(fresh) != 1:
        return {"single": fresh} if fresh else {}
    news = {"single": [], "later": without(store["later"], fresh)}
    if store["more"]:
        return news | {"once": [*store["once"], *without(fresh, store["once"])]}
    return news | {"once": [], "failed": [*store["failed"], *without([*store["once"], *fresh], store["failed"])]}


def left_out(store, trial):
    """Args:
        store: the memory of this program, which already knows what is to blame.
        trial: what he was not well with; he is well again without it.

    Returns:
        What the last look found, but with what was new among those that wait, and with the older version where he has
        one. As soon as the one at fault is known, the others come next, and what hoped for one of them in vain stays out.
        Else the owner reads the opposite of all this until the next look ends.
    """
    fresh, report = trial["fresh"], store["report"]
    if not report:
        return report
    waiting = [settled(row, store["failed"]) for row in report["waiting"]]
    why = held(fresh, GITHUB, SINGLE) | held(store["once"], WALLE, AGAIN) | held(store["failed"], WALLE, ILL)
    rows = by_number([*waiting, *(row_of(pull, why[tuple(pull[:2])]) for pull in fresh)])
    older = [pull for pull in store["live"] if any(pull[0] == each[0] for each in fresh)]
    joined = sorted([*without(report["joined"], fresh), *older])
    is_known = fresh and not store["single"] and not store["later"]
    return report | (freed(joined, rows) if is_known else {"joined": joined, "waiting": rows})


def settled(row, failed):
    """Args:
        row: what the status shows of one that waits.
        failed: those that made him ill alone, and nothing they may need can come any more.

    Returns:
        The same, for one of them without the hope for one more try.
    """
    if [row["number"], row.get("commit")] not in failed:
        return row
    return row | {"reasons": [ILL if text == AGAIN else text for text in row["reasons"]]}


def freed(joined, rows):
    """Args:
        joined: the pull requests he should have.
        rows: what the status shows of those that wait.

    Returns:
        Both, but what waited only for its turn now comes next.
    """
    free = [row for row in rows if row["reasons"] == [SINGLE]]
    numbers = [row["number"] for row in free]
    comes = [[row["number"], row["commit"], row["title"]] for row in free]
    return {"joined": sorted([*(pull for pull in joined if pull[0] not in numbers), *comes]), "waiting": without(rows, free)}


def by_number(rows):
    """Args:
        rows: what the status shows of pull requests that wait. When a number is there twice, the last one counts.

    Returns:
        One for each number, in their order.
    """
    return [row for _, row in sorted({row["number"]: row for row in rows}.items())]


def new_ones(store, looked):
    """Args:
        store: the memory of this program.
        looked: every open pull request with the files it changes, and why it waits when it does.

    Returns:
        Number and newest commit of each that passes and that he does not have.
    """
    there = [pull[:2] for pull in store["live"]]
    return [[pull.number, pull.head] for pull, _, why in looked if not why and [pull.number, pull.head] not in there]


def in_line(store, state, looked, is_new):
    """Args:
        store: the memory of this program.
        state: what he would have if everything came at once.
        looked: every open pull request with the files it changes, and why it waits when it does.
        is_new: whether the owner's main in it gives him something else than the one he has.

    Returns:
        Why something waits for its turn, by its number and newest commit. When several things were new and he fell ill,
        the owner's main comes first, without what was new and then without what he had. After it comes the first half of
        what made him ill together, and so on, until only one is left to blame. The rest comes at once then, and after it,
        one after the other, what gets one more try.
    """
    new, suspect = new_ones(store, looked), store["suspect"]
    if is_new and (suspect["again"] or suspect["main"] == state.main):
        return held([*new, *(store["live"] if suspect["alone"] else [])], GITHUB, SINGLE)
    fresh = [pull[:2] for pull in brings(state, store["live"])]
    doubted = common(fresh, store["single"])
    part = doubted[: (len(doubted) + 1) // 2] or common(fresh, store["later"])[:1]
    if not part:
        return {}
    turn = [] if is_new else part
    return held(without(new, turn), GITHUB, SINGLE)


def held(pulls, who, text):
    """Args:
        pulls: number and commit of pull requests, and maybe more.
        who: whose turn it is.
        text: why.

    Returns:
        Why each of them stays out, by its number and commit.
    """
    return {tuple(pull[:2]): [Reason(who, text)] for pull in pulls}


def kept_out(store, looked, late, back, tried):
    """Args:
        store: the memory of this program.
        looked: every open pull request with the files it changes, and why it waits when it does.
        late: why nothing new comes now, or "".
        back: why a pull request brings back what the owner closed, by its number and newest commit.
        tried: those that made him ill alone while others still waited, and that have no turn now.

    Returns:
        Why a pull request stays out although it passes, by its number and newest commit.
    """
    new = new_ones(store, looked) if late else []
    return held(new, GITHUB, late) | held(tried, WALLE, AGAIN) | held(store["failed"], WALLE, ILL) | back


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


def with_older(git, store, facts, apart):
    """Args:
        git: repository of the Pi.
        store: the memory of this program.
        facts: everything the live state depends on.
        apart: why a pull request stays out although it passes, by its number and newest commit.

    Returns:
        Every open pull request as looked at, but as he has it for one whose newest commit is late. Those newest ones, with
        their reasons. And the live state of all that.
    """
    had = {row[0].number: row for row in facts.stays if row[0].state == "open"}
    live = {number: head for number, head, _ in store["live"]}
    store.keep(waits=behind(store["waits"], live, facts.looked, {number: row[2] for number, row in had.items()}))
    late = newer_ones(facts.looked, had, store["waits"], apart)
    looked = tuple((*had[row[0].number][:2], []) if row[0].number in late else row for row in facts.looked)
    return looked, tuple(late.values()), assemble(git, replace(facts, looked=looked), apart)


def has_more(store, looked, fresh, waits):
    """Args:
        store: the memory of this program.
        looked: every open pull request with the files it changes, and why it waits when it does.
        fresh: number and commit of what would be new if nothing waited for its turn.
        waits: why something of that waits for its turn, by its number and commit.

    Returns:
        Whether something new waits for its turn, for one more try after what comes now, or only for GitHub.
    """
    turns = [pull for pull in fresh if tuple(pull) in waits] or common(without(new_ones(store, looked), fresh), store["later"])
    asked = [[pull.number, pull.head] for pull, _, reasons in looked if {reason.who for reason in reasons} == {GITHUB}]
    return bool(turns or without(asked, [pull[:2] for pull in store["live"]]))


def in_turn(git, store, facts, late):
    """Args:
        git: repository of the Pi.
        store: the memory of this program.
        facts: everything the live state depends on.
        late: why nothing new comes now, or "".

    Returns:
        What with_older returns, for what has its turn. One that made him ill alone while others still waited has it only
        when nothing else is new. Whether something new still waits then goes into the memory.
    """
    apart = kept_out(store, facts.looked, late, facts.back, [*store["once"], *store["later"]])
    found = with_older(git, store, facts, apart)
    if store["later"] and not brings(found[2], store["live"]):
        apart = kept_out(store, facts.looked, late, facts.back, store["once"])
        found = with_older(git, store, facts, apart)
    is_new = moves(git, store["main"], facts.main)
    waits = {} if is_bad(store, facts.main) else in_line(store, found[2], facts.looked, is_new)
    store.keep(more=has_more(store, facts.looked, [pull[:2] for pull in brings(found[2], store["live"])], waits))
    return with_older(git, store, facts, waits | apart) if waits else found


def merged_rows(rows):
    """Args:
        rows: pull requests that wait, each with its reasons. One can be there twice, as he has it and with its newest
            commit.

    Returns:
        The same in the order of their numbers, each once with all its reasons.
    """
    pulls, why = {pull.number: pull for pull, _ in rows}, {pull.number: {} for pull, _ in rows}
    for pull, reasons in rows:
        why[pull.number] |= dict.fromkeys(reasons)
    return tuple((pulls[number], tuple(why[number])) for number in sorted(pulls))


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
