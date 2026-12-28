import json
import os
import sys
import time
import tomllib
from dataclasses import dataclass
from datetime import datetime, timezone
from pathlib import Path

import log_reader
import verdict
from box import Config, started
from memory import Memory, merged

SETTINGS = Path(__file__).resolve().parents[1] / "settings.toml"
DAY = 86400
USAGE = "Usage: compaction_tune.py run | show"


@dataclass(frozen=True)
class Check:
    """Args:
        state: what the next check has to know.
        row: the line for the history.
        lines: messages for the operator.
    """

    state: dict
    row: dict
    lines: list


def base(live, state, template, start):
    """Args:
        live: the limit that Hermes has now, or None.
        state: the state of the last check.
        template: the limit of a new container.
        start: when the container started.

    Returns:
        The limit to go on from. A new container loses the limit; any other difference was made by hand and stays.
    """
    is_new_container = start > state["checked"] and live == template
    return state["limit"] if live is None or is_new_container else live


def stuck_in(cases):
    return sum(case["floor"] is not None and case["floor"] >= case["limit"] for case in cases)


def messages(old, live, found, state):
    """Args:
        old: the limit of the last check, or None without one.
        live: the limit that Hermes has now, or None.
        found: the limit before the verdict.
        state: the verdict.

    Returns:
        The names of the texts to tell about the limit.
    """
    if state.limit != found:
        return ["raised" if state.limit > found else "lowered"]
    if found != live:
        return ["restored"]
    return ["outside"] if state.why == verdict.OUTSIDE and old != live else []


def beginning(live, template, now):
    limit = template if live is None else live
    return {"limit": limit, "since": 0, "checked": now, "is_told": False, "tight": {}, "cases": []}


def caused_by(limit, cases, since):
    """Args:
        limit: the limit now.
        cases: every compaction that is known.
        since: when this limit was set.

    Returns:
        The compactions that show how this limit works.
    """
    return [case for case in cases if case["is_by_limit"] and case["limit"] == limit and case["at"] > since]


def still_tight(tight, oldest):
    return {limit: at for limit, at in tight.items() if at > oldest}


def moved(last, limit, found, now):
    """Args:
        last: the state of the last check.
        limit: the limit before the verdict.
        found: the verdict.
        now: the time of this check.

    Returns:
        What the state says about the limit from now on.
    """
    since = last["since"] if found.limit == limit else now
    tight = last["tight"] | ({str(limit): now} if found.limit > limit else {})
    return {"limit": found.limit, "since": since, "checked": now, "tight": tight}


def check(settings, memory, live, now):
    """Args:
        settings: the settings of the skill.
        memory: the memory, which is only read here.
        live: the limit that Hermes has now, or None.
        now: the time of this check.

    Returns:
        What to do, without doing it.
    """
    rules = settings["limits"]
    last = memory.state if memory.state else beginning(live, rules["template"], now)
    last = last | {"tight": still_tight(last["tight"], now - rules["remember_days"] * DAY)}
    limit = base(live, last, rules["template"], started(Path(settings["proc"])))
    new, unread = log_reader.read(Path(settings["logs"]), settings["triggers"])
    cases = merged(last["cases"], new, rules["keep"])
    own, recent = caused_by(limit, cases, last["since"]), cases[-rules["window"]:]
    found = verdict.judged(limit, own[-rules["window"]:], [int(key) for key in last["tight"]], rules)
    stuck = stuck_in(recent)
    is_news = stuck >= rules["stuck_cases"] and not last["is_told"]
    names = messages(last["limit"] if memory.state else None, live, limit, found)
    names += ["stuck"] * is_news + ["damaged"] * memory.is_damaged
    facts = {"old": limit, "new": found.limit, "stuck": stuck, "seen": len(recent)} | rules
    is_told = stuck > 0 and (last["is_told"] or is_news)
    row = {
        "at": datetime.fromtimestamp(now, timezone.utc).isoformat(timespec="seconds"), "limit": limit,
        "new": found.limit, "why": found.why, "cases": len(own), "floor": found.floor, "runway": found.runway,
        "stuck": stuck, "seen": len(recent), "unread": unread,
    }
    state = moved(last, limit, found, now) | {"is_told": is_told, "cases": cases}
    return Check(state, row, [settings["texts"][name].format(**facts) for name in names])


def main(arguments, path):
    """Args:
        arguments: the words after the name of the program.
        path: the settings file.

    Returns:
        The exit code. `run` prints only what the operator should know, `show` prints the check and changes nothing.
    """
    if arguments not in (["run"], ["show"]):
        raise SystemExit(USAGE)
    os.umask(0o077)
    settings = tomllib.loads(path.read_text(encoding="utf-8"))
    config, memory = Config(settings["hermes"]), Memory(Path(settings["state"]))
    live = config.read()
    result = check(settings, memory, live, time.time())
    if arguments == ["show"]:
        print(json.dumps(result.row))
        return 0
    memory.save(result.state)
    if result.state["limit"] != live:
        config.write(result.state["limit"])
    memory.note(result.row)
    if result.lines:
        print("\n".join(result.lines))
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:], SETTINGS))
