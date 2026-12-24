from __future__ import annotations

import datetime
import json
import shutil
import urllib.error
import urllib.parse
import urllib.request
import uuid
from pathlib import Path

from .config import HOME, Config, note
from .run import Failure
from .second import NONE

COPY_AGE = datetime.timedelta(hours=36)
SECOND_AGE = datetime.timedelta(days=3)
TRIAL_AGE = datetime.timedelta(days=40)
TEST_AGE = datetime.timedelta(hours=8)
SLACK = datetime.timedelta(hours=1)
AGAIN = datetime.timedelta(days=7)
CUT_AGE = datetime.timedelta(days=3)
FULL = 0.10
AWAKE = range(8, 21)
WAIT = 30
TELEGRAM = "https://api.telegram.org"
QUIET = ("second", "trial", "copy", "stuck")
Found = dict[str, tuple[str, str]]


def age(moment: str, now: datetime.datetime) -> datetime.timedelta:
    return now - datetime.datetime.fromisoformat(moment)


def lately(moment: str, now: datetime.datetime) -> bool:
    return bool(moment) and age(moment, now) < CUT_AGE


def spell(span: datetime.timedelta) -> str:
    hours = int(span.total_seconds() // 3600)
    return f"{hours} hours" if hours < 72 else f"{hours // 24} days"


def disk_problem(folder: Path) -> Found:
    """Args:
        folder: the folder of the copies.

    Returns:
        What is wrong with it or its disk, under a name.
    """
    try:
        if not (folder / "config").is_file():
            return {"gone": ("The data disk holds no copies. Is it connected?", str(folder))}
        usage = shutil.disk_usage(folder)
    except OSError as error:
        return {"gone": ("The data disk cannot be read", str(error))}
    if usage.free / usage.total < FULL:
        return {"disk": (f"The data disk is nearly full, {usage.free / usage.total:.0%} are free", "")}
    return {}


def problems(config: Config, state: dict, now: datetime.datetime) -> Found:
    """Args:
        config: the settings.
        state: what the runs noted.
        now: the present moment.

    Returns:
        A sentence and a reason per problem, under a name that stays the same while the problem lasts.
    """
    found = {**disk_problem(Path(config.folder))}
    test = state["trial"]

    def since(moment: str) -> datetime.timedelta:
        return age(moment if moment else state["installed"], now)

    if since(state["newest"]) < -SLACK:
        found["clock"] = ("The newest copy lies in the future. Is the clock of the Pi right?", state["newest"])
    if since(state["newest"]) > COPY_AGE:
        found["copy"] = (f"No good copy for {spell(since(state['newest']))}", state["night"]["why"])
    if config.second != NONE:
        found |= afar(state, since(state["second"]["reached"]), now)
    if not test["ok"]:
        found["trial"] = ("The test of a copy failed", test["why"])
    elif since(test["passed"]) > TRIAL_AGE:
        found["trial"] = (f"No copy was tested for {spell(since(test['passed']))}", "")
    return found | leftovers(state, now)


def afar(state: dict, away: datetime.timedelta, now: datetime.datetime) -> Found:
    """Args:
        state: what the runs noted.
        away: how long the second place got no copy.
        now: the present moment.

    Returns:
        What is wrong in the second place, under a name.
    """
    found = {}
    second = state["second"]
    if away > SECOND_AGE:
        found["second"] = (f"The second place got no copy for {spell(away)}", second["why"])
    if second["damaged"]:
        found["second-damaged"] = (f"The second place holds {len(second['damaged'])} damaged files", "")
    if state["lost"]:
        months = f"months: {' '.join(state['lost'])}"
        found["lost"] = ("The second place lost or changed files of older copies", months)
    if state["unsearched"] and age(state["unsearched"], now) > SECOND_AGE:
        found["unsearched"] = ("Nobody could search the second place for lost files", "")
    return found


def leftovers(state: dict, now: datetime.datetime) -> Found:
    """Args:
        state: what the runs noted.
        now: the present moment.

    Returns:
        What a restore, a test, the list of deletions and a new state file left to tell, under a name.
    """
    found = {}
    if lately(state["reset"], now):
        found["reset"] = ("The notes of the backup were lost or damaged and start over", "")
    if lately(state["cut"], now):
        found["cut"] = ("A restore was cut off; walle is back as he was before it", "")
    worn = state["worn"]
    if lately(worn["at"], now):
        hurt = f"{worn['files']} changed files, {worn['copies']} copies hurt"
        found["worn"] = ("The data disk changed or lost files of older copies", hurt)
    if state["stuck"]:
        found["stuck"] = ("A restore was cut off and walle is not back yet", state["stuck"])
    if state["deletions"]["why"]:
        found["deletions"] = ("The list of deletions could not be read", state["deletions"]["why"])
    if state["many"]:
        found["many"] = ("Very many people took back their consent at once. Is that right?", state["many"])
    if state["testing"] and age(state["testing"], now) > TEST_AGE:
        found["testing"] = ("The monthly test did not come to its end. Run make backup-test", "")
    return found


def request(config: Config, text: str, token: str) -> urllib.request.Request:
    """Args:
        config: the settings.
        text: the message.
        token: the token of the account that writes the messages.

    Returns:
        The request that sends the message.

    Raises:
        Failure: when the settings name no known messenger.
    """
    head = {"Content-Type": "application/json"}
    if config.news == "matrix":
        room = urllib.parse.quote(config.news_to, safe="")
        url = f"{config.news_server}/_matrix/client/v3/rooms/{room}/send/m.room.message/{uuid.uuid4().hex}"
        body = {"msgtype": "m.text", "body": text}
        return urllib.request.Request(
            url, json.dumps(body).encode(), {**head, "Authorization": f"Bearer {token}"}, method="PUT"
        )
    if config.news == "telegram":
        body = {"chat_id": config.news_to, "text": text}
        return urllib.request.Request(f"{TELEGRAM}/bot{token}/sendMessage", json.dumps(body).encode(), head)
    raise Failure(f"BACKUP_NEWS '{config.news}' is not matrix, telegram or none")


def tell(config: Config, text: str) -> None:
    """Args:
        config: the settings.
        text: the message.

    Raises:
        Failure: when the message was not taken; the token is never part of the reason.
    """
    token = HOME / "news_token"
    if not token.is_file():
        raise Failure(f"{token} is missing; run make backup-install")
    try:
        with urllib.request.urlopen(request(config, text, token.read_text(encoding="utf-8").strip()), timeout=WAIT):
            return
    except urllib.error.HTTPError as error:
        error.close()
        raise Failure(f"{config.news} refused the message with status {error.code}") from None
    except (OSError, ValueError) as error:
        raise Failure(f"{config.news} is out of reach: {type(error).__name__}") from None


def worded(sentence: str, reason: str) -> str:
    return f"{sentence} ({reason})" if reason else sentence


def spoken(current: Found, told: dict[str, str]) -> list[str]:
    """Args:
        current: the present problems.
        told: those the owner heard of already.

    Returns:
        The sentences of the others. The messenger never hears a reason that can name the second place, a file of
        walle or a person; make status shows it.
    """
    return [
        sentence if name in QUIET else worded(sentence, reason)
        for name, (sentence, reason) in current.items()
        if name not in told
    ]


def report(config: Config, state: dict, now: datetime.datetime) -> str:
    """Args:
        config: the settings.
        state: what the runs noted.
        now: the present moment.

    Returns:
        What was sent. A problem is told once, again after it was gone, and once a week while it lasts.

    Raises:
        Failure: when the message was not taken; make status shows that too.
    """
    current = problems(config, state, now)
    told = {name: moment for name, moment in state["told"].items() if name in current and age(moment, now) < AGAIN}
    new = spoken(current, told)
    if new and config.news != NONE:
        if now.hour not in AWAKE:
            return "a problem waits for the morning"
        try:
            tell(config, "\n".join(["Backup of walle:", *new, "make status shows more."]))
        except Failure as error:
            note({"silent": error.short})
            raise
    note({"told": {name: now.isoformat() for name in current} | told, "silent": ""})
    return "\n".join([f"{len(new)} new problems", *new])


def status(config: Config, state: dict, now: datetime.datetime) -> str:
    """Args:
        config: the settings.
        state: what the runs noted.
        now: the present moment.

    Returns:
        The age of the newest good copy in both places and every present problem with its reason.
    """

    def line(place: str, moment: str) -> str:
        if not moment:
            return f"{place}: no good copy yet"
        when = datetime.datetime.fromisoformat(moment)
        return f"{place}: newest good copy {when:%Y-%m-%d %H:%M}, {spell(age(moment, now))} old"

    lines = [line("backup on the data disk", state["newest"])]
    if config.second == NONE:
        lines.append("backup in the second place: not set up")
    else:
        lines.append(line("backup in the second place", state["second"]["newest"]))
    found = problems(config, state, now)
    if state["silent"]:
        found["silent"] = ("The last message did not reach you", state["silent"])
    lines += [f"PROBLEM: {worded(*texts)}" for texts in found.values()]
    return "\n".join(lines)
