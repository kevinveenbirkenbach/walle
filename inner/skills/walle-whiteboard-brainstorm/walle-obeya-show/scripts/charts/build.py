from . import contacts, forecast, records, timeline, traffic

HOUR = 3600
READERS = {
    "station": records.station,
    "pieces": records.pieces,
    "steps": records.steps,
    "jobs": records.appointments,
}


def plan(settings, now):
    """
    Args:
        settings: The settings of both pictures.
        now: The present in seconds.

    Returns:
        The canvas that shows when something is expected to be done.
    """
    step = settings["step_minutes"] * 60
    now = forecast.floor(now, step)
    view = (now, step)
    groups = []
    for group in settings["groups"]:
        parts = [records.readable(READERS[part], settings[part], view) for part in group["parts"]]
        groups.append((group["heading"], [row for rows in parts for row in rows]))
    scale = timeline.Scale(now, now - settings["hours_back"] * HOUR, now + settings["hours_ahead"] * HOUR)
    return timeline.draw(groups, scale)


def talk(settings, now):
    """
    Args:
        settings: The settings of both pictures.
        now: The present in seconds.

    Returns:
        The canvas that shows who was in contact when.
    """
    until = forecast.floor(now, settings["step_minutes"] * 60)
    own = settings["contacts"]
    span = (contacts.first_day(until - 1)[0], until)
    return contacts.draw(traffic.peers(own, span), until, own["uncovered"])


def pictures(settings, now):
    """
    Args:
        settings: The settings of both pictures.
        now: The present in seconds.

    Returns:
        SVG text, width and height by name. The same records in the same quarter of an hour give the same bytes.
    """
    drawn = {"timeline": plan(settings, now), "contacts": talk(settings, now)}
    return {name: (canvas.finish(), canvas.width, canvas.height) for name, canvas in drawn.items()}
