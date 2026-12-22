def sick(container, tried):
    """Args:
        container: name, state and health as Docker tells them.
        tried: True when a restart of it was already tried.

    Returns:
        True when it is unhealthy, or did not come back from our own restart.
    """
    if container["state"] == "exited":
        return tried
    return container["state"] == "running" and container["health"] == "unhealthy"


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
    if sick(container, record is not None and record["tries"] > 0):
        if record is None:
            return {"tries": 0, "next": up, "well": None}
        return record | {"well": None}
    if record is None:
        return None
    if container["state"] != "running" or container["health"] == "starting":
        return record
    return None if well(record, up, minutes) else record


def plan(records, containers, up, config):
    """Args:
        records: container name to its tries, as returned by the last call.
        containers: what Docker lists now.
        up: seconds since the start.
        config: the table [containers].

    Returns:
        The new records, the one container to restart now or None, and the names given up on.
    """
    kept, due, lost = {}, [], []
    for container in containers:
        name = container["name"]
        known = dict(records[name]) if name in records else None
        record = follow(known, container, up, config["well_minutes"])
        if record is None:
            continue
        kept[name] = record
        if up >= record["next"] and sick(container, record["tries"] > 0):
            (due if record["tries"] < len(config["waits"]) else lost).append(name)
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
    return {"tries": record["tries"] + 1, "next": up + wait, "well": None}
