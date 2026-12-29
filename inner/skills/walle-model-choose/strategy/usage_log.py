import re
from dataclasses import dataclass, field
from datetime import datetime

STAMP = re.compile(r"\d{4}-\d\d-\d\d \d\d:\d\d:\d\d")
CALL = re.compile(r" \[([^\]]+)\] agent\.conversation_loop: API call #\d+: model=(\S+) .*?latency=([\d.]+)s")
FIELD = re.compile(r"\b(in|out|cache|write)=(\d+)(?:/\d+)?(?=\s|$)")
LIMITED = "Primary provider rate-limited"
SWITCHED = "Fallback activated"
HOUR = 3600


@dataclass(frozen=True)
class Call:
    """Args:
        at: when the answer was there, in seconds.
        session: the chat or run it belongs to.
        model: the model that answered.
        seconds: how long it took.
        tokens: tokens by kind; `in` holds those of `cache` and `write`, too. Empty when the log has none.
    """

    at: float
    session: str
    model: str
    seconds: float
    tokens: dict


@dataclass
class Usage:
    """Args:
        calls: every call of the time.
        switches: how often a chat went on with another model.
        limited: the hours in which the main model was refused. Hermes writes a line at each look, not at each switch.
    """

    calls: list = field(default_factory=list)
    switches: int = 0
    limited: set = field(default_factory=set)


def is_wanted(line):
    return bool(CALL.search(line)) or LIMITED in line or SWITCHED in line


def wanted_lines(path):
    with path.open(encoding="utf-8", errors="replace") as log:
        return set(filter(is_wanted, log))


def lines(folder, since):
    """Args:
        folder: the folder of the logs.
        since: seconds; older lines are left out.

    Returns:
        Time and text of each line once, also when the log rotates meanwhile.
    """
    found = set().union(*map(wanted_lines, sorted(folder.glob("agent.log*"))))
    stamped = [(STAMP.match(line), line) for line in sorted(found)]
    timed = [(datetime.fromisoformat(stamp[0]).timestamp(), line) for stamp, line in stamped if stamp]
    return [(at, line) for at, line in timed if at >= since]


def read(folder, since):
    usage = Usage()
    for at, line in lines(folder, since):
        call = CALL.search(line)
        if call:
            tokens = {key: int(value) for key, value in FIELD.findall(line)}
            usage.calls.append(Call(at, call[1], call[2], float(call[3]), tokens))
        elif LIMITED in line:
            usage.limited.add(at // HOUR)
        else:
            usage.switches += 1
    return usage


def rates(prices, model, size):
    """Args:
        prices: the price list.
        model: name of the model, with or without its maker.
        size: tokens of the prompt; a long one costs more.

    Returns:
        Dollars for a million tokens by kind, or None when the list does not know the model.
    """
    name = model.rpartition("/")[2]
    maker = prices.get("anthropic" if name.startswith("claude") else "openai")
    known = maker["models"].get(name) if maker else None
    cost = known.get("cost") if known else None
    if not cost:
        return None
    for tier in cost.get("tiers") or []:
        if size > tier["tier"]["size"]:
            cost = cost | tier
    return cost


def dollars(prices, call):
    """Args:
        prices: the price list.
        call: one call.

    Returns:
        Its list price, or None when the tokens or the price are unknown.
    """
    tokens = {"cache": 0, "write": 0} | call.tokens
    cost = rates(prices, call.model, tokens["in"]) if {"in", "out"} <= tokens.keys() else None
    if not cost:
        return None
    rate = {"cache_read": cost["input"], "cache_write": cost["input"]} | cost
    fresh = tokens["in"] - tokens["cache"] - tokens["write"]
    cached = tokens["cache"] * rate["cache_read"] + tokens["write"] * rate["cache_write"]
    return (fresh * rate["input"] + cached + tokens["out"] * rate["output"]) / 1_000_000
