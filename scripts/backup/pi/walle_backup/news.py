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
CUT_AGE = datetime.timedelta(days=3)
FULL = 0.10
AWAKE = range(8, 21)
WAIT = 30
TELEGRAM = "https://api.telegram.org"


def age(moment: str, now: datetime.datetime) -> datetime.timedelta:
    return now - datetime.datetime.fromisoformat(moment)


def spell(span: datetime.timedelta) -> str:
    hours = int(span.total_seconds() // 3600)
    return f"{hours} hours" if hours < 72 else f"{hours // 24} days"


def disk_problem(folder: Path) -> dict[str, str]:
    """Args:
        folder: the folder of the copies.

    Returns:
        What is wrong with it or its disk, under a name.
    """
    if not (folder / "config").is_file():
        return {"gone": f"{folder} holds no copies. Is the data disk connected?"}
    usage = shutil.disk_usage(folder)
    if usage.free / usage.total < FULL:
        return {"disk": f"The data disk is nearly full, {usage.free / usage.total:.0%} are free"}
    return {}


def problems(config: Config, state: dict, now: datetime.datetime) -> dict[str, str]:
    """Args:
        config: the settings.
        state: what the runs noted.
        now: the present moment.

    Returns:
        One sentence per problem, under a name that stays the same while the problem lasts.
    """
    found = {**disk_problem(Path(config.folder))}
    second, trial = state["second"], state["trial"]

    def since(moment: str) -> datetime.timedelta:
        return age(moment if moment else state["installed"], now)

    if since(state["newest"]) > COPY_AGE:
        found["copy"] = f"No good copy for {spell(since(state['newest']))}. {state['night']['why']}"
    if config.second != NONE and since(second["reached"]) > SECOND_AGE:
        found["second"] = f"The second place was not reached for {spell(since(second['reached']))}. {second['why']}"
    if config.second != NONE and second["damaged"]:
        found["second-damaged"] = f"The second place holds {len(second['damaged'])} damaged files"
    if not trial["ok"]:
        found["trial"] = f"The monthly test failed: {trial['why']}"
    elif since(trial["passed"]) > TRIAL_AGE:
        found["trial"] = f"No copy was tested for {spell(since(trial['passed']))}"
    return found | leftovers(state, now)


def leftovers(state: dict, now: datetime.datetime) -> dict[str, str]:
    """Args:
        state: what the runs noted.
        now: the present moment.

    Returns:
        What a restore and the list of deletions left to tell, under a name.
    """
    found = {}
    if state["cut"] and age(state["cut"], now) < CUT_AGE:
        found["cut"] = "A restore was cut off; walle is back as he was before it"
    if state["deletions"]["why"]:
        found["deletions"] = f"The list of deletions could not be read. {state['deletions']['why']}"
    if state["stuck"]:
        found["stuck"] = f"A restore was cut off and walle is not back yet. {state['stuck']}"
    return found


def request(config: Config, text: str, token: str) -> urllib.request.Request:
    """Args:
        config: the settings.
        text: the message.
        token: the token of walle's own account.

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
        raise Failure(f"{config.news} was not reached: {type(error).__name__}") from None


def report(config: Config, state: dict, now: datetime.datetime) -> str:
    """Args:
        config: the settings.
        state: what the runs noted.
        now: the present moment.

    Returns:
        What was sent. Each problem is told once, and again only after it was gone.
    """
    current = problems(config, state, now)
    new = {name: text for name, text in current.items() if name not in state["told"]}
    if new and config.news != NONE:
        if now.hour not in AWAKE:
            return "a problem waits for the morning"
        tell(config, "\n".join(["Backup of walle:", *new.values(), "make status shows more."]))
        note({"told": list(current)})
    elif not new:
        note({"told": list(current)})
    return "\n".join([f"{len(new)} new problems", *new.values()])


def status(config: Config, state: dict, now: datetime.datetime) -> str:
    """Args:
        config: the settings.
        state: what the runs noted.
        now: the present moment.

    Returns:
        The age of the newest good copy in both places and every present problem.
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
    lines += [f"PROBLEM: {text}" for text in problems(config, state, now).values()]
    return "\n".join(lines)
