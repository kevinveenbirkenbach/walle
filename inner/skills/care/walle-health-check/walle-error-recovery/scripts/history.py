import json
import re
import sqlite3
from contextlib import closing
from dataclasses import dataclass, field
from datetime import datetime
from pathlib import Path

from archive import Finding, finding, judged

OWN = "walle-error-recovery"
SCANNER = "scanner"
JOB = re.compile(r"[0-9a-f]{12}")
QUERY = Path(__file__).with_name("ledger.sql")
SLACK = 30
LARGEST = 4_000_000
CLEAN = Finding("", None, "")
DELIVERY = Finding("delivery", None, "")
ORDER = (
    "access", "limit", "timeout", "network", "interrupted", "false_ok", "blocked", "delivery", "declared", "prerun",
    "monitor", "script", "run", "source",
)


@dataclass(frozen=True)
class Run:
    """Args:
        job: ID of the job.
        start: when it began, in seconds.
        end: when it ended.
        what: what went wrong, or CLEAN.
    """

    job: str
    start: float
    end: float
    what: Finding


@dataclass
class History:
    """Args:
        runs: every run that a source tells about, some of them twice.
        awake: jobs that somebody still expects to work.
        own: jobs of this skill, which it never looks at.
        unread: records that could not be read.
        broken: sources that could not be read at all.
    """

    runs: list = field(default_factory=list)
    awake: set = field(default_factory=set)
    own: set = field(default_factory=set)
    unread: int = 0
    broken: list = field(default_factory=list)


def moment(text):
    return datetime.fromisoformat(text).timestamp()


def is_own(job):
    skills, script = job.get("skills"), job.get("script")
    names = skills if isinstance(skills, list) else [skills]
    return OWN in [*names, job.get("skill"), Path(script).stem if script else None]


def is_awake(job):
    return job.get("state") != "paused" or str(job.get("paused_reason")).startswith("Auto-paused by scheduler")


def last_what(job):
    status = job.get("last_status")
    if status == "error":
        return finding("run", str(job.get("last_error")))
    return {"ok": CLEAN, "delivery_failed": DELIVERY}.get(status)


def job_runs(job, since):
    """Args:
        job: one record of jobs.json.
        since: seconds; an older failure counts only while it is still the last word of the job.

    Returns:
        The runs that the record tells about.
    """
    found, what, failure = [], last_what(job), job.get("last_failure")
    if job.get("last_run_at") and what:
        end = moment(job["last_run_at"])
        found.append(Run(job["id"], end, end, what))
    if failure and moment(failure["at"]) >= since:
        end = moment(failure["at"])
        found.append(Run(job["id"], end, end, finding("run", str(failure.get("detail")))))
    return found


def read_job(job, since, history):
    if not JOB.fullmatch(job["id"]):
        raise ValueError("not an ID")
    if is_own(job):
        history.own.add(job["id"])
        return
    if is_awake(job):
        history.awake.add(job["id"])
    history.runs += job_runs(job, since)


def read_jobs(path, since, history):
    for job in json.loads(path.read_text(encoding="utf-8"))["jobs"]:
        try:
            read_job(job, since, history)
        except (AttributeError, KeyError, TypeError, ValueError):
            history.unread += 1


def ledger_run(row):
    job, status, delivery, start, end, error = row
    if not JOB.fullmatch(job):
        raise ValueError("not an ID")
    what = DELIVERY if delivery == "failed" else CLEAN
    if status == "unknown":
        what = Finding("interrupted", None, "")
    if status == "failed":
        what = finding("run", error)
    return Run(job, moment(start), moment(end), what)


def read_ledger(path, since, history):
    with closing(sqlite3.connect(f"{path.resolve().as_uri()}?mode=ro", uri=True, timeout=10)) as database:
        rows = database.execute(QUERY.read_text(encoding="utf-8")).fetchall()
    for row in rows:
        try:
            run = ledger_run(row)
        except (TypeError, ValueError):
            history.unread += 1
            continue
        if run.end >= since:
            history.runs.append(run)


def archive_run(file, since, false_ok):
    """Args:
        file: the archive of one run.
        since: seconds; an older file is not opened.
        false_ok: answers that hide a failure behind a good status.

    Returns:
        The failed run, or None.
    """
    state = file.stat()
    if state.st_mtime < since:
        return None
    if state.st_size > LARGEST:
        raise ValueError("too large")
    what = judged(file.read_text(encoding="utf-8"), false_ok)
    return Run(file.parent.name, state.st_mtime, state.st_mtime, what) if what else None


def archives(path):
    folders = [each for each in path.iterdir() if JOB.fullmatch(each.name) and not each.is_symlink()]
    return sorted(file for folder in folders for file in folder.glob("*.md") if not file.is_symlink())


def read_archives(path, since, history, false_ok):
    for file in archives(path):
        try:
            run = archive_run(file, since, false_ok)
        except FileNotFoundError:
            continue
        except (OSError, ValueError):
            history.unread += 1
            continue
        if run:
            history.runs.append(run)


def is_same(one, other):
    return one.job == other.job and one.start - SLACK <= other.end and other.start - SLACK <= one.end


def joined(one, other):
    first, second = sorted((one.what, other.what), key=lambda what: ORDER.index(what.kind))
    what = Finding(first.kind, first.http or second.http, first.error or second.error)
    return Run(one.job, min(one.start, other.start), max(one.end, other.end), what)


def faults(runs):
    """Args:
        runs: runs of all sources.

    Returns:
        Each failed run once, although several sources tell about it.
    """
    found = []
    for run in sorted((run for run in runs if run.what != CLEAN), key=lambda run: (run.job, run.end)):
        if found and is_same(found[-1], run):
            found[-1] = joined(found[-1], run)
        else:
            found.append(run)
    return sorted(found, key=lambda run: run.end)


def clean_times(runs, failed):
    """Args:
        runs: runs of all sources.
        failed: the result of faults().

    Returns:
        The end of the newest run of each job that no source calls a failure.
    """
    newest = {}
    for run in sorted((run for run in runs if run.what == CLEAN), key=lambda run: run.end):
        if not any(is_same(fault, run) for fault in failed):
            newest[run.job] = run.end
    return newest


def read(home, since, false_ok):
    """Args:
        home: the cron folder of Hermes, which is only read.
        since: seconds; older runs are left out.
        false_ok: answers that hide a failure behind a good status.

    Returns:
        The history without the runs of this skill itself.
    """
    history = History()
    steps = (
        ("jobs", lambda: read_jobs(home / "jobs.json", since, history)),
        ("ledger", lambda: read_ledger(home / "executions.db", since, history)),
        ("archives", lambda: read_archives(home / "output", since, history, false_ok)),
    )
    for name, step in steps:
        try:
            step()
        except (OSError, KeyError, TypeError, ValueError, sqlite3.Error):
            history.broken.append(name)
    history.runs = [run for run in history.runs if run.job not in history.own]
    return history
