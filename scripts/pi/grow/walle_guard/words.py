import time

from walle_grow.git import Unanswered
from walle_grow.judge import GITHUB, OWNER, WALLE
from walle_grow.rules import RulesError

from walle_guard.box import BoxError, Deployed

LONGEST = 3500
HEADS = ((OWNER, "Waits for you:"), (GITHUB, "Still being checked:"), (WALLE, "Waits for walle:"))
SOURCE = (
    'His program does not read your main. Follow "Choose the inner source" in docs/developer/configuration.md '
    "and choose upstream"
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
        pull: a pull request that waits.
        reasons: why.

    Returns:
        What make grow-status and the messages need of it.
    """
    texts = [reason.text for reason in reasons]
    return {"number": pull.number, "title": pull.title, "who": turn(reasons), "reasons": texts}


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


def back_message(places, pulls, main_is_new, well):
    """Args:
        places: where everything lies.
        pulls: number and title of what was new.
        main_is_new: whether something the owner merged was new, too.
        well: whether he is well again.

    Returns:
        The one message that says that he fell ill and went back.
    """
    lines = [f"- {title}: {link(places, number)}" for number, title in pulls]
    if pulls and main_is_new:
        head = "I fell ill, so I went back to what I had before. New were your last merge on GitHub and this:"
        do = "Do not merge it yet. Next I try your merge without it."
    elif pulls:
        head = "I tried this and fell ill, so I went back to what I had before:"
        do = "Do not merge it. Close it, or let me mend it first."
    elif main_is_new:
        head = "I fell ill with what you merged last on GitHub, so I went back to what I had before."
        do = "Please undo that merge, or let me mend it."
    else:
        head = "I fell ill when something left me, so I went back to what I had before."
        do = "make grow-status shows what is still in me."
    end = "I am well again." if well else "I am still not well. Please run: make diagnose-hermes"
    return "\n".join([head, *lines, do, end])


def trouble(error, moment):
    """Args:
        error: what cut the look off.
        moment: Unix time of it.

    Returns:
        What the owner reads about it. The exact words of the error go to the journal.
    """
    when = clock(moment)
    if isinstance(error, Unanswered):
        return f"GitHub gave no answer on {when}. Everything stays as it is, and the next look asks again."
    if isinstance(error, Deployed):
        return f"A deploy of his box ran on {when}. The next look goes on."
    if isinstance(error, BoxError):
        return f"His box did not do its part on {when}. Is he switched on? The next look goes on."
    if isinstance(error, RulesError):
        return f"This program cannot read your rules on {when}: {error}. If they are new, run make grow-on."
    return f"Something went wrong on {when}: {error}. The next look tries again."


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


def held(store):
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
    wanted = [pull[:2] for pull in store["report"]["joined"]] if store["report"] else []
    for number, commit, title in held(store):
        lines += [f"  {number}  {title}", f"      {link(places, number)}"]
        if [number, commit] not in wanted:
            lines.append("      Changed, merged or closed since. He follows with the next switch.")
    return lines


def good_to_know(store):
    """Args:
        store: the memory of this program.

    Returns:
        The lines below everything else, none when there is nothing to say.
    """
    notes = list(store["report"]["notes"])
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
    if store["undone"]:
        off = f"Growing is off since {clock(store['off'])}, but something is left to do for that. Run make grow-off."
        return "\n".join([*ill, off, *in_him(store, places)])
    if store["off"]:
        off = f"Growing is off since {clock(store['off'])}. walle has only what you accepted. To start it: make grow-on"
        return "\n".join([*ill, off])
    report = store["report"]
    if not report:
        return "\n".join([*ill, "Growing is on. The first look comes within 20 minutes.", *in_him(store, places)])
    waiting = [line for who, head in HEADS for line in section(report, places, who, head)]
    head = f"Growing is on. Last look: {clock(report['at'])}"
    return "\n".join([*ill, head, *in_him(store, places), *waiting, *good_to_know(store)])
