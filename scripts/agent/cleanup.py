#!/usr/bin/env python3

import contextlib
import datetime
import fcntl
import functools
import os
import pwd
import shutil
import subprocess
import sys
import time
from pathlib import Path

import clock
import clones
import entries
import packs
import reasons

CLONES_DIR = "/srv/hermes-local"
TMP_DIR = "/tmp"  # nocheck: security.temp-path -- tempfile answers with the current folder while the disk is full
LOG_AGE = 14 * clock.DAY
SESSION_AGE = 90 * clock.DAY
EXPORT_WEEK_DAYS = 7
IDLE_DAYS = 14
DISK_LIMIT_PERCENT = 80
IMAGES_LIMIT_GB = 5
CACHE_LIMIT_GB = 2
SKIP_PREFIXES = (".", "walle-cleanup", "hermes-snap")
UNITS_GB = {"B": 1e-9, "KB": 1e-6, "MB": 1e-3, "GB": 1.0, "TB": 1e3}
MODES = ("--apply", "--auto")
CUT_OFF = "the run that deleted it was cut off, so files of it may be gone"
STEP_ERRORS = (OSError, ValueError, LookupError, packs.NotPacked)


class Busy(Exception):
    pass


class Report:
    def __init__(self, now):
        self.now = now
        self.apply = False
        self.doubt = None
        self.lines = []
        self.actions = []
        self.failures = 0
        self.deleted = 0

    def fail(self, action):
        self.failures += 1
        self.actions.append(action)

    @property
    def code(self):
        return 1 if self.failures else 0

    @property
    def needed(self):
        return "yes" if self.actions else "no"


def run(args):
    try:
        done = subprocess.run(["sudo", *entries.PATIENCE, *args], capture_output=True, text=True, check=False)
    except FileNotFoundError:
        return None
    return done.stdout.strip() if done.returncode == 0 else None


def human(size):
    value = float(size)
    for unit in "BKMGT":
        if value < 1024:
            return f"{value:.0f}B" if unit == "B" else f"{value:.1f}{unit}"
        value /= 1024
    return f"{value:.1f}P"


def own_entries(report, root, owner_uid):
    for name in sorted(os.listdir(root)):
        if name.startswith(SKIP_PREFIXES):
            continue
        path = os.path.join(root, name)
        try:
            mine = os.lstat(path).st_uid == owner_uid
        except FileNotFoundError:
            continue
        except OSError as error:
            report.lines.append(f"   keep   {entries.plain(name)} (cannot be checked: {entries.explain(error)})")
            report.fail(f"temp directory: {entries.plain(name)} cannot be checked: {entries.explain(error)}")
            continue
        if mine:
            yield entries.plain(name), path


def delete(report, around, name, tree):
    """Args:
        report: the Report of this run.
        around: the Around of this run.
        name: how the entry is called in the report.
        tree: what `entries.look` found.

    Returns:
        The word for the report and why the entry stays, or None when it is gone.
    """
    try:
        entries.remove(tree, functools.partial(reasons.last_look, around))
    except entries.Kept as error:
        return "keep  ", str(error)
    except (OSError, entries.Halted) as error:
        report.fail(f"temp directory: {name} {entries.explain(error)}")
        return "FAILED", entries.explain(error)
    return "DELETED", None


def clean_entry(report, around, name, path):
    """Args:
        report: the Report of this run.
        around: the Around of this run.
        name: how the entry is called in the report.
        path: where it is.

    Returns:
        Its size, and True when it is gone or would be.
    """
    tree, reason = reasons.judge(path, around)
    word = "keep  " if reason else "would delete"
    if reason is None and report.apply:
        word, reason = delete(report, around, name, tree)
    size = human(tree.size)
    report.lines.append(f"   {word} {name} {size} ({reason})" if reason else f"   {word} {name} {size}")
    return tree.size, reason is None


def bring_back(report, root):
    for shelf in entries.shelves(root):
        for name in os.listdir(shelf):
            if not report.apply:
                report.actions.append(f"temp directory: {entries.plain(name)} waits in {entries.plain(shelf)} for a run that acts")
                continue
            try:
                entries.put_back(os.path.join(shelf, name), os.path.join(root, name))
                report.lines.append(f"   back   {entries.plain(name)} ({CUT_OFF})")
            except OSError as error:
                report.lines.append(f"   FAILED {entries.plain(name)} (not back in its place: {entries.explain(error)})")
                report.fail(f"temp directory: {entries.plain(name)} is not back in its place: {entries.explain(error)}")
        if report.apply and not os.listdir(shelf):
            os.rmdir(shelf)


def clean_tmp(report):
    report.lines.append("1. temp directory (own entries, over 3d, not open, no clone with open work)")
    root = os.path.realpath(TMP_DIR)
    bring_back(report, root)
    around = reasons.look_around(report.now, report.doubt, [TMP_DIR, CLONES_DIR])
    total = removed_size = 0
    for name, path in own_entries(report, root, pwd.getpwnam(clones.AGENT_USER).pw_uid):
        try:
            size, gone = clean_entry(report, around, name, path)
        except FileNotFoundError:
            continue
        total += size
        removed_size += size if gone else 0
        report.deleted += gone
    for trouble in sorted(around.troubles):
        report.fail(f"temp directory: not everything can be checked: {trouble}")
    removed = report.deleted
    word = "deleted" if report.apply else "would delete"
    report.lines.append(f"   own total {human(total)}; {word} {removed} entries, {human(removed_size)}")
    if report.apply and removed:
        report.actions.append(f"temp directory: {removed} entries deleted ({human(removed_size)})")


def bring_back_log(report, path):
    name = entries.plain(os.path.basename(path))
    try:
        packs.bring_back(path)
        report.lines.append(f"   back   {name} (the run that packed it was cut off)")
    except OSError as error:
        report.lines.append(f"   FAILED {name} (not back in its place: {entries.explain(error)})")
        report.fail(f"log {name} is not back in its place: {entries.explain(error)}")


def rotate_logs(report):
    report.lines.append("2. Hermes logs (gzip rotated over 14d; nothing deleted)")
    files = packs.find_files("logs")
    old = packs.rotated_logs(files, report.now - LOG_AGE)
    report.lines.append(f"   {len(old)} rotated logs over 14d, {human(sum(item[1] for item in old))}")
    if not report.apply:
        return
    for path in packs.left_aside(files):
        bring_back_log(report, path)
    for path, _, date in old:
        name = entries.plain(os.path.basename(path))
        try:
            packs.pack_log(path, date)
        except packs.Waits as error:
            report.lines.append(f"   keep   {name} ({error})")
        except FileNotFoundError:
            report.lines.append(f"   keep   {name} (it has another name by now)")
        except (OSError, packs.NotPacked) as error:
            report.lines.append(f"   FAILED {name} ({entries.explain(error)})")
            report.fail(f"log {name} is not compressed: {entries.explain(error)}")


def export_due(apply, old):
    return apply and bool(old) and time.localtime().tm_mday <= EXPORT_WEEK_DAYS


def export_sessions(report):
    report.lines.append("3. Hermes sessions (export over 90d; nothing deleted)")
    files = packs.find_files("sessions")
    old = [item for item in files if report.now - item[2] > SESSION_AGE]
    report.lines.append(f"   {len(files)} session files, {len(old)} over 90d ({human(sum(item[1] for item in old))})")
    if export_due(report.apply, old):
        exported = packs.export_sessions(old)
        done = "exported to archive/ (originals kept)" if exported else "already exported today (originals kept)"
        report.lines.append(f"   {done}")


def gigabytes(text):
    number = "".join(char for char in text if char.isdigit() or char == ".")
    unit = "".join(char for char in text if char.isalpha()).upper()
    return float(number) * UNITS_GB[unit]


def report_docker(report):
    report.lines.append("4./5. Docker (report only)")
    table = run(["docker", "system", "df"])
    rows = run(["docker", "system", "df", "--format", "{{.Type}}|{{.Reclaimable}}"])
    if table is None or rows is None:
        report.lines.append("   docker not readable")
        report.fail("docker is not readable by the cleanup job")
        return
    report.lines.extend("   " + line for line in table.splitlines())
    limits = {"Build Cache": CACHE_LIMIT_GB, "Images": IMAGES_LIMIT_GB}
    for row in rows.splitlines():
        kind, reclaimable = row.split("|", 1)
        size = reclaimable.split()[0]
        if kind in limits and gigabytes(size) > limits[kind]:
            report.actions.append(f"docker {kind.lower()} reclaimable {size}: operator or integrator may prune")


def report_clone(report, around, name, path):
    """Args:
        report: the Report of this run.
        around: the Around of this run.
        name: how the clone is called in the report.
        path: where it is.
    """
    tree = entries.look(os.path.realpath(path))
    found = list(clones.states(tree))
    repo, state = next(((repo, state) for repo, state in found if state.open_work), found[0])
    idle = (report.now - tree.newest) / clock.DAY
    verdict = "KEEP (open work)" if state.open_work else "clean and pushed"
    numbers = f"dirty={state.dirty} unpushed={state.unpushed} stash={state.stash}"
    report.lines.append(f"   {name} {human(tree.size)} {numbers} idle={idle:.0f}d -> {verdict}")
    if state.open_work and (state.notes or repo != "."):
        report.lines.append(f"      {reasons.describe(repo, state)}")
    if state.open_work or idle <= IDLE_DAYS:
        return
    reason = reasons.needed_now(tree, around)
    if reason:
        report.lines.append(f"      no candidate for deletion: {reason}")
    else:
        report.actions.append(f"clone {name} is clean and pushed, idle {idle:.0f}d: deletion candidate")


def report_clones(report):
    report.lines.append("6. clones (report only)")
    around = reasons.look_around(report.now, report.doubt, [TMP_DIR, CLONES_DIR])
    for name in sorted(os.listdir(CLONES_DIR)):
        path = os.path.join(CLONES_DIR, name)
        if not os.path.isdir(os.path.join(path, ".git")):
            continue
        try:
            report_clone(report, around, entries.plain(name), path)
        except FileNotFoundError:
            report.lines.append(f"   {entries.plain(name)} changes right now, so it was not checked")
        except STEP_ERRORS as error:
            report.lines.append(f"   FAILED {entries.plain(name)} ({entries.explain(error)})")
            report.fail(f"clone {entries.plain(name)} cannot be checked: {entries.explain(error)}")


def report_disk(report):
    usage = shutil.disk_usage("/")
    percent = usage.used * 100 / usage.total
    report.lines.append(f"Disk /: {human(usage.used)} of {human(usage.total)} ({percent:.0f}%)")
    if percent > DISK_LIMIT_PERCENT:
        report.actions.append(f"disk usage {percent:.0f}% (over {DISK_LIMIT_PERCENT}%)")


STEPS = {
    "temp directory": clean_tmp,
    "logs": rotate_logs,
    "sessions": export_sessions,
    "docker": report_docker,
    "clones": report_clones,
    "disk": report_disk,
}


def collect(report):
    for title, step in STEPS.items():
        try:
            step(report)
        except STEP_ERRORS as error:
            report.lines.append(f"   FAILED {title} ({entries.explain(error)})")
            report.fail(f"{title}: {entries.explain(error)}")


def write_last_run(apply, code, needed, deleted):
    stamp = datetime.datetime.fromtimestamp(time.time(), datetime.UTC).isoformat(timespec="seconds")
    mode = "APPLY" if apply else "DRY-RUN"
    text = f"time={stamp}\nmode={mode} deleted={deleted}\nACTION_NEEDED={needed} rc={code}\n"
    target = Path(__file__).resolve().with_name("last-run.txt")
    staging = target.with_name(".last-run.tmp")
    try:
        staging.write_text(text, encoding="utf-8")
        staging.chmod(0o644)
        os.replace(staging, target)
    except OSError:
        target.unlink(missing_ok=True)
        raise


def apply_requested(argv):
    unknown = [word for word in argv if word not in MODES]
    if unknown:
        raise ValueError(f"unknown argument: {' '.join(unknown)}")
    marker = Path(__file__).resolve().with_name("apply.enabled")
    return "--apply" in argv or ("--auto" in argv and marker.exists())


@contextlib.contextmanager
def only_run():
    """Raises:
        Busy: another run holds the lock.
    """
    path = Path(__file__).resolve().with_name(".cleanup.lock")
    lock = os.open(path, os.O_RDWR | os.O_CREAT, 0o600)
    try:
        fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
    except BlockingIOError as error:
        os.close(lock)
        raise Busy from error
    try:
        yield
    finally:
        os.close(lock)


def remember_clock(report, memory):
    try:
        clock.remember(memory)
    except OSError as error:
        report.fail(f"what is known about the clock cannot be written: {entries.explain(error)}")


def show(report):
    print(f"MODE={'APPLY' if report.apply else 'DRY-RUN'}")
    print("\n".join(report.lines))
    if report.actions:
        print("PROPOSALS/ACTIONS:")
        print("\n".join("  - " + action for action in report.actions))
    sys.stdout.flush()


def work(report, memory):
    with contextlib.suppress(OSError):
        write_last_run(report.apply, 1, "unknown", 0)
    collect(report)
    remember_clock(report, memory)
    show(report)
    write_last_run(report.apply, report.code, report.needed, report.deleted)
    print(f"ACTION_NEEDED={report.needed}", flush=True)
    return report.code


def main(argv):
    report = Report(time.time())
    try:
        with only_run():
            try:
                report.apply = apply_requested(argv)
                memory = clock.check(report.now)
                report.doubt = memory["doubt"]
                return work(report, memory)
            except BaseException:
                write_last_run(report.apply, 1, "unknown", report.deleted)
                raise
    except Busy:
        print("another run is still going on, so this one did nothing")
        print("ACTION_NEEDED=yes")
        return 1
    except Exception:
        print("ACTION_NEEDED=yes", flush=True)
        raise


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
