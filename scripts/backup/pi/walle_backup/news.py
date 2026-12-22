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


def problems(config: Config, state: dict, free: float, now: datetime.datetime) -> dict[str, str]:
    """Args:
        config: the settings.
        state: what the runs noted; installed is always in it.
        free: the free share of the data disk, 0 to 1.
        now: the present moment.

    Returns:
        One sentence per problem, under a name that stays the same while the problem lasts.
    """
    found = {}
    begin = state["installed"]
    copied = age(state.get("newest") or begin, now)
    if copied > COPY_AGE:
        why = state.get("night", {}).get("why") or "no run took place"
        found["copy"] = f"No good copy for {spell(copied)}: {why}"
    if config.second != NONE:
        second = state.get("second", {})
        reached = age(second.get("reached") or begin, now)
        if reached > SECOND_AGE:
            found["second"] = f"The second place was not reached for {spell(reached)}: {second.get('why', '')}"
        if second.get("damaged"):
            found["second-damaged"] = f"The second place holds {len(second['damaged'])} damaged files"
    trial = state.get("trial", {})
    if trial and not trial["ok"]:
        found["trial"] = f"The monthly test failed: {trial['why']}"
    elif age(trial.get("passed") or begin, now) > TRIAL_AGE:
        found["trial"] = f"No copy was tested for {spell(age(trial.get('passed') or begin, now))}"
    if free < FULL:
        found["disk"] = f"The data disk is nearly full, {free:.0%} are free"
    if state.get("cut") and age(state["cut"], now) < CUT_AGE:
        found["cut"] = "A restore was cut off; walle is back as he was before it"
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


def free_share(config: Config) -> float:
    usage = shutil.disk_usage(Path(config.folder))
    return usage.free / usage.total


def report(config: Config, state: dict, now: datetime.datetime) -> str:
    """Args:
        config: the settings.
        state: what the runs noted.
        now: the present moment.

    Returns:
        What was sent. Each problem is told once, and again only after it was gone.
    """
    current = problems(config, state, free_share(config), now)
    told = [name for name in state.get("told", []) if name in current]
    new = [name for name in current if name not in told]
    if new and config.news != NONE:
        if now.hour not in AWAKE:
            return "a problem waits for the morning"
        tell(config, "\n".join(["Backup of walle:", *(current[name] for name in new), "make status shows more."]))
        told += new
    if told != state.get("told", []):
        note({"told": told})
    return "; ".join(current[name] for name in new) or "nothing new"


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

    lines = [line("backup on the data disk", state.get("newest", ""))]
    if config.second == NONE:
        lines.append("backup in the second place: not set up")
    else:
        lines.append(line("backup in the second place", state.get("second", {}).get("newest", "")))
    lines += [f"PROBLEM: {text}" for text in problems(config, state, free_share(config), now).values()]
    why = state.get("deletions", {}).get("why")
    if why:
        lines.append(f"PROBLEM: the list of deletions could not be read: {why}")
    return "\n".join(lines)
