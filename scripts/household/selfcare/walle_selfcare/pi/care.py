GONE = "gone"
DUE, LOST = "due", "lost"


def ailing(container):
    """Args:
        container: name, state and health as Docker tells them.

    Returns:
        True when it is unhealthy or falls over again and again.
    """
    return container["health"] == "unhealthy" or container["state"] == "restarting"


def sick(container, record):
    """Args:
        container: name, state, health and clean as Docker tells them.
        record: tries so far, or None.

    Returns:
        True when it is ailing or never came back from our own restart. One that ran again
        and stopped later, or that ended cleanly, was stopped by somebody.
    """
    if container["state"] == "exited":
        tried = record is not None and record["tries"] > 0 and not record["ran"]
        return tried and not container["clean"]
    return ailing(container)


def well(record, up, minutes):
    """Args:
        record: tries of a container that is healthy now.
        up: seconds since the start.
        minutes: how long it must stay healthy.

    Returns:
        True when its tries can be forgotten.
    """
    if record["well"] is None:
        record["well"] = up
    return up - record["well"] >= minutes * 60


def follow(record, container, up, minutes):
    """Args:
        record: tries so far, or None for a container that never was ill.
        container: name, state and health as Docker tells them.
        up: seconds since the start.
        minutes: how long it must stay healthy until its tries are forgotten.

    Returns:
        The record as it is now, or None when there is nothing to remember.
    """
    ill, runs = sick(container, record), container["state"] == "running"
    if record is None:
        fresh = {"tries": 0, "next": up, "well": None, "ran": True, "lost": False}
        return fresh if ill else None
    record["ran"] = record["ran"] or runs
    if ill:
        return record | {"well": None}
    quiet = runs or container["state"] == GONE
    if not quiet or container["health"] == "starting":
        return record
    return None if well(record, up, minutes) else record


def missing(records, containers):
    """Args:
        records: container name to its tries.
        containers: what Docker lists now.

    Returns:
        A stand-in for every container with tries that Docker does not list now.
    """
    there = {container["name"] for container in containers}
    return [
        {"name": name, "state": GONE, "health": ""}
        for name, record in records.items()
        if name not in there and record["tries"]
    ]


def judge(record, container, up, tries):
    """Args:
        record: tries so far; marked as lost here once the last one did not help.
        container: name, state and health as Docker tells them.
        up: seconds since the start.
        tries: how often it is restarted at most.

    Returns:
        DUE when it can be restarted now, LOST when it is given up on, else None.
    """
    if up < record["next"]:
        return None
    ill = sick(container, record)
    if record["tries"] < tries:
        return DUE if ill else None
    record["lost"] = record["lost"] or ill
    return LOST if record["lost"] else None


def plan(records, containers, up, config):
    """Args:
        records: container name to its tries, as returned by the last call.
        containers: what Docker lists now.
        up: seconds since the start.
        config: the table [containers].

    Returns:
        The new records, the one container to restart now or None, and the names given up on;
        a name stays given up until its tries are forgotten. A container that is missing now
        keeps its tries as long as one that is well.
    """
    kept, due, lost = {}, [], []
    for container in [*containers, *missing(records, containers)]:
        name = container["name"]
        known = dict(records[name]) if name in records else None
        record = follow(known, container, up, config["well_minutes"])
        if record is None:
            continue
        kept[name] = record
        verdict = judge(record, container, up, len(config["waits"]))
        if verdict == DUE:
            due.append(name)
        if verdict == LOST:
            lost.append(name)
    return kept, due[0] if due else None, lost


def count(record, up, config):
    """Args:
        record: tries of the container that is restarted now.
        up: seconds since the start.
        config: the table [containers].

    Returns:
        The record with one more try and a longer wait.
    """
    wait = config["waits"][record["tries"]] * 60
    return {
        "tries": record["tries"] + 1,
        "next": up + wait,
        "well": None,
        "ran": False,
        "lost": False,
    }
