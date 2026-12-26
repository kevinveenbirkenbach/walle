import time

from walle_grow.git import Unanswered
from walle_grow.judge import GITHUB, OWNER, WALLE
from walle_grow.rules import RulesError
from walle_grow.state import Full

from walle_guard.box import BoxError, Busy, Deployed

LONGEST = 3500
HEADS = ((OWNER, "Waits for you:"), (GITHUB, "Still being checked:"), (WALLE, "Waits for walle:"))
SOURCE = (
    'His program does not read your main. Follow "Choose the inner source" in docs/developer/configuration.md '
    "and choose upstream"
)
UNWELL_AT_HOME = (
    "Growing is off and walle has your main, but he is not well with it. If you merged something just now, undo that on "
    "GitHub and run make grow-off again. Else run make diagnose-hermes"
)
LATER = "He is not well right now. He takes it when he is."
BAD_MAIN = (
    "He fell ill with what you merged or changed last on GitHub, so he stays with the version before it, and nothing new "
    "comes until your main changes. He tries it again once a day. What you close still leaves him."
)
OLD_MAIN = (
    " The Pi did not reach GitHub, so this is your main as it was when it last did. If you merged or undid something since "
    "then, run make grow-off again when the internet is back."
)
UNWELL = (
    "I am not well, and going back to what I had before did not help. So nothing that was new is to blame, and it gets "
    "another try when I am well again. Please run: make diagnose-hermes"
)


def clock(moment):
    """Args:
        moment: Unix time.

    Returns:
        Day and time as people at home read it.
    """
    return time.strftime("%d.%m. %H:%M", time.localtime(moment))


def link(places, number):
    """Args:
        places: where everything lies.
        number: a pull request.

    Returns:
        Its address.
    """
    return f"{places.site}/{places.owner}/pull/{number}"


def turn(reasons):
    """Args:
        reasons: why a pull request waits.

    Returns:
        Whose turn it is; the owner comes first, because nobody else can go on then.
    """
    turns = {reason.who for reason in reasons}
    return next(who for who in (OWNER, WALLE, GITHUB) if who in turns)


def row_of(pull, reasons):
    """Args:
        pull: number, commit and title of a pull request that waits.
        reasons: why.

    Returns:
        What make grow-status and the messages need of it.
    """
    number, commit, title = pull
    texts = [reason.text for reason in reasons]
    return {"number": number, "commit": commit, "title": title, "who": turn(reasons), "reasons": texts}


def live_message(places, pulls):
    """Args:
        places: where everything lies.
        pulls: number and title of what is new.

    Returns:
        The one message that says so.
    """
    lines = [f"- {title}: {link(places, number)}" for number, title in pulls]
    end = (
        "You need to do nothing. You do not like it? Open the link and close it on GitHub, then it leaves me "
        "within some hours. At once: make grow-off on your computer."
    )
    return "\n".join(["I have grown. New since now:", *lines, end])


def waiting_message(places, rows):
    """Args:
        places: where everything lies.
        rows: what waits, with its reasons.

    Returns:
        The one message that says so.
    """
    lines = []
    for row in rows:
        more = len(row["reasons"]) - 1
        rest = f" There is more to know: make grow-status shows {more} more." if more else ""
        lines.append(f"- {row['title']}: {row['reasons'][0]}{rest} {link(places, row['number'])}")
    end = "Nothing happens until you decide: merge it on GitHub if you want it, close it if not. No hurry."
    return "\n".join(["This waits for you:", *lines, end])


def back_message(places, trial, has_more, hoped):
    """Args:
        places: where everything lies.
        trial: what he fell ill with; he is well again without it.
        has_more: whether others still wait for their turn.
        hoped: what the status shows of the others that made him ill alone before and hoped for one that came after.

    Returns:
        The one message that says so.
    """
    pulls = trial["fresh"] or trial["pulls"]
    lines = [f"- {title}: {link(places, number)}" for number, _, title in pulls]
    if not pulls:
        head = "I fell ill with what you merged last on GitHub, so I went back to what I had before."
        do = "Please undo that merge, or let me mend it."
    elif trial["smaller"]:
        head = "Something had to leave me, and I fell ill without it. Now I have only what you accepted. I left this out:"
        do = "You need to do nothing. It comes back with the next switch, and if I fall ill again, in parts."
    elif trial["main_is_new"] and not trial["fresh"]:
        head = "I fell ill with what you merged or changed last on GitHub, so I went back to what I had before. Maybe one of these needs what you took away:"
        do = "You need to do nothing. Next I try your version without them, and if I am well with it, they come back."
    elif trial["main_is_new"]:
        head = "I fell ill, so I went back to what I had before. New were your last merge on GitHub and this:"
        do = "Do not merge it yet. Next I try your merge without it."
    elif len(pulls) > 1:
        head = "I tried this and fell ill, so I went back to what I had before:"
        do = "Do not merge it yet. Next I try one half of it and then smaller parts, one every six hours, until I know which one it is."
    elif has_more:
        head = "I tried this and fell ill, so I went back to what I had before:"
        do = "Do not merge it yet. Maybe it needs something else that is new, so it gets one more try after that."
    else:
        head = "I tried this and fell ill, so I went back to what I had before:"
        do = "\n".join(["Do not merge it. Close it, or let me mend it first.", *others(places, hoped)])
    return "\n".join([head, *lines, do, "I am well again."])


def others(places, rows):
    """Args:
        places: where everything lies.
        rows: what the status shows of those that made him ill alone before and hoped for one of the others.

    Returns:
        The lines about them, none when there are none.
    """
    lines = [f"- {row['title']}: {link(places, row['number'])}" for row in rows]
    return lines and ["The same goes for this. I fell ill with it before, and nothing new helped:", *lines]


def trouble(error, moment):
    """Args:
        error: what cut the look off.
        moment: Unix time of it.

    Returns:
        What the owner reads about it. The exact words of the error go to the journal.
    """
    when = clock(moment)
    if isinstance(error, Unanswered):
        return f"GitHub gave no answer on {when}. Nothing new comes, and the next look asks again."
    if isinstance(error, Deployed):
        return f"A deploy of his box ran on {when}, or one that was cut off left its sign, which ends by itself after six hours. The next look goes on."
    if isinstance(error, Busy):
        return f"On {when} he was busy, and a switch that was cut off waits for that. The next look goes on."
    if isinstance(error, BoxError):
        return f"His box did not do its part on {when}. Is he switched on? The next look goes on."
    if isinstance(error, Full):
        return f"Nothing new comes since {when}: {error} What you closed still leaves."
    if isinstance(error, RulesError):
        return f"This program cannot read your rules on {when}: {error}. If they are new, run make grow-on. Until then nothing new comes, also not from your main. What you close or take back still leaves."
    return f"Something went wrong on {when}: {error}. The next look tries again."


def unwritten(error):
    """Args:
        error: what the disk of the Pi said.

    Returns:
        What the owner does when walle went home, but the Pi cannot note it.
    """
    return f"The Pi cannot note that growing is off ({error}), so make grow-status still shows the time before. Make room on its disk, then run make grow-off again"


def short(message):
    """Args:
        message: a message to the owner.

    Returns:
        As much of it as every messenger takes.
    """
    return message if len(message) <= LONGEST else f"{message[: LONGEST - 1]}…"


def differs(since):
    """Args:
        since: Unix time when both programs last came to the same result.

    Returns:
        What the owner reads as long as the box and the Pi do not agree.
    """
    return (
        f"The program in his box does not show the same result as this one since {clock(since)}, so nothing new of his comes. What you merge or close still counts. "
        "For up to an hour that is normal. Later it is most often his GitHub key: missing, or too old after 90 days."
    )


def unread(numbers):
    """Args:
        numbers: pull requests the owner closed that nobody can read.

    Returns:
        What the owner should know about them, "" when there is none.
    """
    if not numbers:
        return ""
    named = ", ".join(map(str, numbers))
    return f"Nobody can read pull request {named}, which you closed: too large or broken. If something of it comes back, this program does not notice it."


def section(report, places, who, head):
    """Args:
        report: what the last look found.
        places: where everything lies.
        who: whose turn it is.
        head: line above the list.

    Returns:
        The lines of this part, none when nobody waits there.
    """
    lines = []
    for row in report["waiting"]:
        if row["who"] == who:
            lines += [f"  {row['number']}  {row['title']}", f"      {link(places, row['number'])}"]
            lines += [f"      {text}" for text in row["reasons"]]
    return ["", head, *lines] if lines else []


def comes_next(store, places):
    """Args:
        store: the memory of this program.
        places: where everything lies.

    Returns:
        The lines about what keeps the rules and is not in him yet, none when nothing is.
    """
    there = [pull[:2] for pull in store["live"]]
    fresh = [pull for pull in store["report"]["joined"] if pull[:2] not in there]
    lines = [line for number, _, title in fresh for line in (f"  {number}  {title}", f"      {link(places, number)}")]
    return ["", "Comes next:", *lines] if lines else []


def in_reach(store):
    """Args:
        store: the memory of this program.

    Returns:
        Every pull request he may have now, also those of a switch that is not finished.
    """
    tried = store["trial"]["pulls"] if store["trial"] else []
    numbers = {pull[0] for pull in store["live"]}
    return [*store["live"], *(pull for pull in tried if pull[0] not in numbers)]


def in_him(store, places):
    """Args:
        store: the memory of this program.
        places: where everything lies.

    Returns:
        The lines about what he has now.
    """
    lines = ["", "In him now:", f"  what you accepted, your main at commit {store['main'][:7]}"]
    wanted = [pull[:2] for pull in (store["report"]["joined"] if store["report"] else store["live"])]
    for number, commit, title in in_reach(store):
        lines += [f"  {number}  {title}", f"      {link(places, number)}"]
        if [number, commit] not in wanted:
            lines.append("      With the next switch it changes or leaves him.")
    return lines


def good_to_know(store):
    """Args:
        store: the memory of this program.

    Returns:
        The lines below everything else, none when there is nothing to say.
    """
    notes = list(store["report"]["notes"]) if store["report"] else []
    if store["begun"]:
        notes.append(f"The look of {clock(store['begun'])} has not ended. Either it still runs, or it was cut off and the next one goes on.")
    if store["outbox"]:
        notes.append(f"{len(store['outbox'])} messages did not reach you yet.")
    return ["", "Good to know:", *(f"  {note}" for note in notes)] if notes else []


def page(store, places):
    """Args:
        store: the memory of this program.
        places: where everything lies.

    Returns:
        What make grow-status shows.
    """
    if not store["good"]:
        return "Growing was never on. To start it: make grow-on NEWS=matrix or NEWS=telegram"
    ill = [] if store["well"] else ["walle is not well. Run: make diagnose-hermes", ""]
    if store["off"]:
        return "\n".join([*ill, *off(store, places)])
    report, look, waiting = store["report"], "The first look comes within 20 minutes.", []
    if report:
        look = f"Last look: {clock(report['at'])}"
        waiting = comes_next(store, places)
        waiting += [line for who, head in HEADS for line in section(report, places, who, head)]
    return "\n".join([*ill, f"Growing is on. {look}", *in_him(store, places), *waiting, *good_to_know(store)])


def off(store, places):
    """Args:
        store: the memory of this program, after make grow-off.
        places: where everything lies.

    Returns:
        The lines about it.
    """
    head = f"Growing is off since {clock(store['off'])}"
    if store["why"]:
        return [f"{head}, but something is left to do: {store['why']}. Run make grow-off again.", *in_him(store, places)]
    return [f"{head}. walle has only what you accepted. To start it: make grow-on"]
