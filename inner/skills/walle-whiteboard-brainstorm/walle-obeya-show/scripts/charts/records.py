import json
import re
from datetime import datetime
from pathlib import Path

from . import forecast
from .timeline import DONE, FORECAST, OPEN, PLANNED, RUNNING, UNREADABLE, WAITING, Row, clock

AT_WORK = ("assigned", "running")
BROKEN = (OSError, ValueError, LookupError, TypeError, AttributeError)


def load(path):
    return json.loads(Path(path).read_text(encoding="utf-8"))


def seconds(stamp):
    moment = datetime.fromisoformat(stamp)
    if moment.tzinfo is None:
        raise ValueError("a time without a zone")
    return moment.timestamp()


def count(amount):
    return f"{amount:,}".replace(",", ".")


def pictures(job):
    return job["picture"]["letztes_bild"] - job["picture"]["erstes_bild"] + 1


def expected(word, anchor, amounts, pace, view):
    """
    Args:
        word: What is known about these jobs, as ordered or at work.
        anchor: The last sign of life of the machine.
        amounts: The pictures of these jobs and of the whole queue.
        pace: The slow and the fast rate, or None.
        view: The present and the rounding step.

    Returns:
        State, words and span. A forecast that has run out is open; it never moves on its own.
    """
    now, step = view
    if pace is None:
        return OPEN, "offen · zu wenig Messwerte", None
    early, late = forecast.window(anchor, *amounts, pace)
    early, late = forecast.floor(early, step), forecast.ceil(late, step)
    if late < now:
        return OPEN, f"offen · sollte bis {clock(late, now)} da sein", None
    if early <= now:
        return RUNNING, f"{word} · bis etwa {clock(late, now)}", (now, late)
    return RUNNING, f"{word} · {clock(early, now)}–{clock(late, now)}", (early, late)


def results(folder, jobs):
    """
    Args:
        folder: Where the station puts the record of each finished job.
        jobs: The jobs of the queue, which know when each was handed over.

    Returns:
        The finished jobs.
    """
    submitted = {job["order"]: job["submitted"] for job in jobs.values() if job["order"]}
    kept = [load(path) for path in sorted(Path(folder).glob("*/protokoll.json"))]
    return [forecast.Done(seconds(each["fertig_um"]), submitted.get(each["auftrag"]), each["bilder"]) for each in kept]


def at_work(jobs, folder):
    """
    Args:
        jobs: The jobs of the queue.
        folder: Where the station puts the record of each finished job.

    Returns:
        The jobs still to be drawn. The queue notices a result later than it arrives, so a job with a record is done.
    """
    arrived = {load(path)["auftrag"] for path in Path(folder).glob("*/protokoll.json")}
    sent = {key: job for key, job in jobs.items() if job["place"] == "station" and job["submitted"]}
    return {key: job for key, job in sent.items() if job["state"] in AT_WORK and job["order"] not in arrived}


def station(settings, view):
    """
    Args:
        settings: Paths of queue and results, names of scenes and the rule for the rate.
        view: The present and the rounding step.

    Returns:
        One row for the finished jobs, one per scene for the open ones and one for films without material.
    """
    now, _ = view
    jobs = load(settings["queue"])["jobs"]
    done = results(settings["results"], jobs)
    rows = finished_row(settings["done"], [each.finished for each in done], now)
    rows += [scene_row(settings, group, done, view) for group in scenes(settings, at_work(jobs, settings["results"]))]
    waiting = sum(job["state"] == "needs-assets" for job in jobs.values())
    return rows + ([Row(f"{waiting} weitere Filme", OPEN, "offen · Material fehlt noch")] if waiting else [])


def finished_row(label, moments, now):
    recent = tuple(sorted(each for each in moments if now - 86400 <= each <= now))
    if not recent:
        return []
    return [Row(label, DONE, f"{len(recent)} in 24 Std., zuletzt {clock(recent[-1], now)}", marks=recent)]


def scenes(settings, jobs):
    found = {}
    for key, job in jobs.items():
        words = re.split(r"[^a-z]+", key.lower())
        name = next((name for word, name in settings["scenes"].items() if word in words), settings["other"])
        found.setdefault(name, []).append(job)
    total = sum(pictures(job) for job in jobs.values())
    return [(name, group, total) for name, group in found.items()]


def scene_row(settings, group, done, view):
    name, jobs, total = group
    switch = seconds("2026-12-30T10:39:00+00:00")
    measured = forecast.station_rates(done, settings["smallest"], settings["recent"], switch)
    pace = forecast.speed(measured)
    since = min(job["submitted"] for job in jobs)
    anchor = max([job["submitted"] for job in jobs] + [each.finished for each in done])
    own = sum(pictures(job) for job in jobs)
    state, text, span = expected("beauftragt", anchor, (own, total), pace, view)
    return Row(f"{name}, {count(own)} Bilder", state, text, since if state == RUNNING else None, span)


def pieces(settings, view):
    """
    Args:
        settings: Paths of the plan and of the pieces drawn here, the kind of range and the rule for the rate.
        view: The present and the rounding step.

    Returns:
        The rows for the pieces this computer draws itself.
    """
    now, _ = view
    ranges = [each for each in load(settings["plan"])["ranges"] if each["kind"] == settings["kind"]]
    done, left = [], 0
    for each in ranges:
        amount = each["last"] - each["first"] + 1
        path = Path(settings["pieces"]) / each["key"] / "piece.json"
        if path.is_file():
            ended = path.stat().st_mtime
            done.append(forecast.Done(ended, ended - load(path)["seconds"], amount))
        else:
            left += amount
    rows = finished_row(settings["done"], [each.finished for each in done], now)
    if not left:
        return rows
    label = f"{settings['label']}, noch {count(left)} Bilder"
    if not done:
        return [*rows, Row(label, OPEN, "offen · noch nichts gemessen")]
    pace = forecast.speed(forecast.rates(done, settings["smallest"], settings["recent"]))
    anchor = max(each.finished for each in done)
    state, text, span = expected("in Arbeit", anchor, (left, left), pace, view)
    return [*rows, Row(label, state, text, anchor if state == RUNNING else None, span)]


def estimate(entry, now):
    """
    Args:
        entry: One estimate kept by hand.
        now: The present.

    Returns:
        Its row. Without times, or once it has expired, it is open.
    """
    if entry["waits_for"]:
        return Row(entry["label"], WAITING, entry["waits_for"])
    if not all(entry.get(key) for key in ("earliest", "latest", "set_at", "expires_at")):
        return Row(entry["label"], OPEN, "offen")
    early, late, ends = (seconds(entry[key]) for key in ("earliest", "latest", "expires_at"))
    told = f"{datetime.fromisoformat(entry['set_at']):%H:%M}"
    if now > min(late, ends):
        return Row(entry["label"], OPEN, f"offen · Schätzung von {told} abgelaufen")
    return Row(entry["label"], FORECAST, f"{clock(early, now)}–{clock(late, now)} · Stand {told}", span=(early, late))


def steps(settings, view):
    """
    Args:
        settings: The state of the film, the folder of its receipts, the names of the steps and the estimates.
        view: The present and the rounding step.

    Returns:
        One row per step and estimate. A step with a receipt is done, whatever was estimated.
    """
    now, _ = view
    state = load(settings["state"])
    kept = load(settings["milestones"]) if Path(settings["milestones"]).exists() else []
    rows = []
    for step, label in settings["labels"].items():
        receipt = Path(settings["receipts"]) / f"{step}.json"
        if state[step] or receipt.exists():
            ended = receipt.stat().st_mtime
            rows.append(Row(label, DONE, f"fertig {clock(ended, now)}", marks=(ended,)))
            continue
        found = [estimate({**entry, "label": label}, now) for entry in kept if entry["step"] == step]
        rows += found if found else [Row(label, OPEN, "offen")]
    return rows + [estimate(entry, now) for entry in kept if not entry["step"]]


def appointments(settings, view):
    """
    Args:
        settings: The file of the scheduled jobs and the names of those worth showing, by job ID.
        view: The present and the rounding step.

    Returns:
        The next run of each, the soonest first.
    """
    now, _ = view
    jobs = {job["id"]: job for job in load(settings["file"])["jobs"]}
    rows = []
    for name, label in settings["labels"].items():
        job = jobs.get(name)
        if not job or not job["enabled"] or not job["next_run_at"]:
            rows.append((float("inf"), Row(label, OPEN, "offen · nicht geplant")))
            continue
        due = seconds(job["next_run_at"])
        words = f"beginnt {clock(due, now)}" if due > now else f"fällig seit {clock(due, now)}"
        rows.append((due, Row(label, PLANNED, words, marks=(due,))))
    return [row for _, row in sorted(rows, key=lambda each: (each[0], each[1].label))]


def readable(read, settings, view):
    """
    Args:
        read: One of the readers above.
        settings: Its settings.
        view: The present and the rounding step.

    Returns:
        Its rows, or one row that says the source cannot be read.
    """
    try:
        return read(settings, view)
    except BROKEN:
        return [Row(settings["name"], UNREADABLE, "nicht lesbar")]
