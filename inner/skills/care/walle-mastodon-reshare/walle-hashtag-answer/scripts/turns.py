from collections import Counter

import ledger as ledgers

HOUR, DAY = ledgers.HOUR, ledgers.DAY
ANSWERS = ("gallery", "refusal")


def take_in(ledger, entry: dict, limits: dict, now: int) -> bool:
    """Returns:
        Whether the question waits now. Otherwise it is dropped without a word and counted.
    """
    items = ledger.state["items"].values()
    mine = [each for each in items if each["author"] == entry["author"] and now - each["noticed"] < DAY]
    waiting = ledger.entries("waiting")
    host = entry["author"].rsplit("@", 1)[-1].casefold()
    same = sum(each["author"].casefold().endswith("@" + host) for each in waiting)
    if len(mine) >= limits["per_person_day"] or len(waiting) >= limits["max_waiting"] or same >= limits["per_server"]:
        ledger.today(now)["dropped"] += 1
        return False
    ledger.state["items"][entry["id"]] = entry
    if len(waiting) + 1 == limits["max_waiting"]:
        ledger.tell("full", "⚠️ Fragen-Galerie: Die Warteschlange ist voll.", now)
    return True


def ordered(ledger, limits: dict, now: int) -> list[dict]:
    """Args:
        ledger: the ledger.
        limits: the table of settings.toml.
        now: the time of this run.

    Returns:
        The waiting questions, the next one first. Up to reorder_above it is first come, first served. Above it:
        questions close to their end by age, then the first question of each person before a second one, then short
        before long, then by age. Every question gets close to its end, so none is passed over for good.
    """
    line = sorted(ledger.entries("waiting"), key=lambda entry: (entry["asked"], entry["id"]))
    if len(line) <= limits["reorder_above"]:
        return line
    turns = Counter(
        entry["author"]
        for entry in ledger.state["items"].values()
        if entry["kind"] in ANSWERS and now - entry["noticed"] < DAY
    )
    ranks = {}
    for place, entry in enumerate(line):
        left = entry["asked"] + limits["max_wait_hours"] * HOUR - now
        is_urgent = left <= limits["urgent_hours"] * HOUR
        is_long = len(entry["text"]) > limits["short_question"]
        ranks[entry["id"]] = (0, 0, False, place) if is_urgent else (1, turns[entry["author"]], is_long, place)
        turns[entry["author"]] += 1
    return sorted(line, key=lambda entry: ranks[entry["id"]])


def room(ledger, limits: dict, now: int) -> int:
    """Returns:
        How many answers may still be sent in this hour.
    """
    items = ledger.state["items"].values()
    sent = [entry for entry in items if entry["kind"] in ANSWERS and now - entry["answered"] < HOUR]
    return max(limits["per_hour"] - len(sent), 0)


def may_draft(ledger, limits: dict, now: int) -> bool:
    is_open = any(entry["kind"] in ANSWERS for entry in ledger.entries("ready", "sending"))
    return not is_open and room(ledger, limits, now) > 0


def may_apologise(ledger, author: str, limits: dict, now: int) -> bool:
    items = ledger.state["items"].values()
    told = [entry["author"] for entry in items if entry["kind"] == "apology" and (
        entry["status"] == "ready" or now - entry["answered"] < DAY
    )]
    return len(told) < limits["apologies_per_day"] and author not in told


def can_send_apology(ledger, author: str, limits: dict, now: int) -> bool:
    sent = [item["author"] for item in ledger.state["items"].values()
            if item["kind"] == "apology" and now - item["answered"] < DAY]
    return len(sent) < limits["apologies_per_day"] and author not in sent


def expire(ledger, limits: dict, now: int) -> None:
    """Args:
        ledger: the ledger; a question past its time becomes one apology, or is dropped and counted beyond the cap.
        limits: the table of settings.toml.
        now: the time of this run.
    """
    longest = limits["max_wait_hours"] * HOUR
    for entry in sorted(ledger.entries("waiting", "ready"), key=lambda each: (each["asked"], each["id"])):
        is_apology = entry["kind"] == "apology"
        if now - (entry["closed"] if is_apology else entry["asked"]) < longest:
            continue
        entry["text"] = ""
        if not is_apology and may_apologise(ledger, entry["author"], limits, now):
            entry.update(kind="apology", status="ready", closed=now)
            ledger.today(now)["expired"] += 1
        else:
            entry["status"] = "dropped"
            ledger.today(now)["dropped"] += 1
