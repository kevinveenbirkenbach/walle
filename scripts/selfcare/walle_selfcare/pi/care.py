def ailing(container):
    """Args:
        container: name, state and health as Docker tells them.

    Returns:
        True when it is unhealthy or falls over again and again.
    """
    return container["health"] == "unhealthy" or container["state"] == "restarting"


def sick(container, record):
    """Args:
        container: name, state and health as Docker tells them.
        record: tries so far, or None.

    Returns:
        True when it is ailing or never came back from our own restart. One that ran again
        and stopped later was stopped by somebody.
    """
    if container["state"] == "exited":
        return record is not None and record["tries"] > 0 and not record["ran"]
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
    if not runs or container["health"] == "starting":
        return record
    return None if well(record, up, minutes) else record


def plan(records, containers, up, config):
    """Args:
        records: container name to its tries, as returned by the last call.
        containers: what Docker lists now.
        up: seconds since the start.
        config: the table [containers].

    Returns:
        The new records, the one container to restart now or None, and the names given up on;
        a name stays given up until its tries are forgotten.
    """
    kept, due, lost = {}, [], []
    for container in containers:
        name = container["name"]
        known = dict(records[name]) if name in records else None
        record = follow(known, container, up, config["well_minutes"])
        if record is None:
            continue
        kept[name] = record
        if up < record["next"]:
            continue
        if record["tries"] < len(config["waits"]):
            due += [name] if sick(container, record) else []
            continue
        record["lost"] = record["lost"] or sick(container, record)
        lost += [name] if record["lost"] else []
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
