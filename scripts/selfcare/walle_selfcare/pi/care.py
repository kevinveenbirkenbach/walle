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


def plan(records, containers, up, config):
    """Args:
        records: container name to its tries, as returned by the last call.
        containers: what Docker lists now.
        up: seconds since the start.
        config: the table [containers].

    Returns:
        The new records, the one container to restart now or None, and the names given up on.
    """
    waits = config["waits"]
    kept, due, lost = {}, None, []
    for container in containers:
        name = container["name"]
        record = dict(records[name]) if name in records else None
        if sick(container, bool(record and record["tries"])):
            record = record or {"tries": 0, "next": up, "well": None}
            record["well"] = None
            if up >= record["next"] and record["tries"] >= len(waits):
                lost.append(name)
            elif up >= record["next"] and due is None:
                due = name
        elif (
            record
            and container["state"] == "running"
            and container["health"] != "starting"
        ):
            if well(record, up, config["well_minutes"]):
                record = None
        if record:
            kept[name] = record
    return kept, due, lost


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
