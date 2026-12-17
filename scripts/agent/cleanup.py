#!/usr/bin/env python3

import datetime
import os
import pwd
import shutil
import subprocess
import sys
import tempfile
import time
from pathlib import Path

DATA_DIR = "/var/lib/docker/volumes/hermes_hermes_data/_data"
CLONES_DIR = "/srv/hermes-local"
TMP_DIR = tempfile.gettempdir()
AGENT_USER = "hermes"
DAY = 86400
FIND_PARTIAL = 1
TMP_AGE = 3 * DAY
LOG_AGE = 14 * DAY
SESSION_AGE = 90 * DAY
EXPORT_WEEK_DAYS = 7
DISK_LIMIT_PERCENT = 80
IMAGES_LIMIT_GB = 5
CACHE_LIMIT_GB = 2
SKIP_PREFIXES = (".", "walle-cleanup", "hermes-snap")
SKIP_DIRS = (".git", "node_modules", ".venv", "__pycache__")
UNITS_GB = {"B": 1e-9, "KB": 1e-6, "MB": 1e-3, "GB": 1.0, "TB": 1e3}


class Report:
    def __init__(self):
        self.lines = []
        self.actions = []


def run(args):
    try:
        done = subprocess.run(args, capture_output=True, text=True, check=False)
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


def tree_info(path):
    size = 0
    newest = os.lstat(path).st_mtime
    for root, dirs, files in os.walk(path, followlinks=False):
        for name in dirs + files:
            try:
                info = os.lstat(os.path.join(root, name))
            except OSError:
                continue
            newest = max(newest, info.st_mtime)
            size += info.st_size if name in files else 0
    return size, newest


def is_open(path):
    pattern = os.path.realpath(path) + "*"
    args = ["sudo", "find", "/proc", "-maxdepth", "3", "(", "-path", "/proc/[0-9]*/fd/*", "-o", "-path", "/proc/[0-9]*/cwd", ")", "-lname", pattern, "-print", "-quit"]
    done = subprocess.run(args, capture_output=True, text=True, check=False)
    return done.returncode > FIND_PARTIAL or done.stdout.strip() != ""


def git_repos(path, depth):
    base = path.rstrip("/").count("/")
    for root, dirs, files in os.walk(path):
        if root.count("/") - base > depth:
            dirs[:] = []
            continue
        if ".git" in dirs or ".git" in files:
            yield root
        dirs[:] = [name for name in dirs if name not in SKIP_DIRS]


def git_count(repo, *args):
    out = run(["runuser", "-u", AGENT_USER, "--", "git", "-C", repo, *args])
    return -1 if out is None else len([line for line in out.splitlines() if line.strip()])


def repo_state(repo):
    return (
        git_count(repo, "status", "--porcelain"),
        git_count(repo, "log", "--branches", "--not", "--remotes", "--oneline"),
        git_count(repo, "stash", "list"),
        git_count(repo, "remote"),
    )


def has_open_work(state):
    dirty, unpushed, stash, remotes = state
    return dirty != 0 or unpushed != 0 or stash != 0 or remotes <= 0


def keep_reason(path, is_dir, newest, now):
    age = now - newest
    if age < TMP_AGE:
        return f"changed {age / DAY:.1f}d ago, under 3d"
    if is_open(path):
        return "in use by a process"
    if not is_dir:
        return None
    for repo in git_repos(path, 4):
        state = repo_state(repo)
        if has_open_work(state):
            return f"clone {os.path.relpath(repo, path)}: dirty={state[0]} unpushed={state[1]} stash={state[2]} remotes={state[3]}"
    return None


def remove(path, is_dir):
    if is_dir:
        shutil.rmtree(path)
    else:
        os.unlink(path)


def entry_facts(path, info):
    is_dir = os.path.isdir(path) and not os.path.islink(path)
    size, newest = tree_info(path) if is_dir else (info.st_size, info.st_mtime)
    return is_dir, size, newest


def own_entries(root, owner_uid):
    for name in sorted(os.listdir(root)):
        path = os.path.join(root, name)
        info = os.lstat(path)
        if info.st_uid == owner_uid and not name.startswith(SKIP_PREFIXES):
            yield name, path, info


def clean_tmp(report, apply, owner_uid, root):
    report.lines.append("1. temp directory (own entries, over 3d, not open, no clone with open work)")
    now = time.time()
    total = removed_size = removed = 0
    for name, path, info in own_entries(root, owner_uid):
        is_dir, size, newest = entry_facts(path, info)
        total += size
        reason = keep_reason(path, is_dir, newest, now)
        if reason:
            report.lines.append(f"   keep   {name} {human(size)} ({reason})")
            continue
        if apply:
            remove(path, is_dir)
        report.lines.append(f"   {'DELETED' if apply else 'would delete'} {name} {human(size)}")
        removed_size += size
        removed += 1
    word = "deleted" if apply else "would delete"
    report.lines.append(f"   own total {human(total)}; {word} {removed} entries, {human(removed_size)}")
    if apply and removed:
        report.actions.append(f"temp directory: {removed} entries deleted ({human(removed_size)})")
    return removed


def find_files(directory, *extra):
    out = run(["sudo", "find", directory, "-type", "f", *extra, "-printf", "%p|%s|%T@\\n"])
    if out is None:
        raise RuntimeError(f"cannot list {directory}")
    rows = [line.split("|") for line in out.splitlines()]
    return [(path, int(size), float(stamp)) for path, size, stamp in rows]


def rotate_logs(report, apply):
    report.lines.append("2. Hermes logs (gzip rotated over 14d; nothing deleted)")
    now = time.time()
    old = [item for item in find_files(f"{DATA_DIR}/logs", "-regex", r".*\.log\.[0-9]+") if now - item[2] > LOG_AGE]
    report.lines.append(f"   {len(old)} rotated logs over 14d, {human(sum(item[1] for item in old))}")
    if apply:
        for path, _, _ in old:
            run(["sudo", "gzip", "-f", path])


def archive_sessions(old):
    archive = f"{DATA_DIR}/archive"
    with tempfile.NamedTemporaryFile("w", suffix=".txt") as listing:
        listing.write("\n".join(item[0] for item in old))
        listing.flush()
        run(["sudo", "mkdir", "-p", archive])
        run(["sudo", "tar", "-czf", f"{archive}/sessions-{time.strftime('%Y%m%d')}.tar.gz", "-T", listing.name])
    run(["sudo", "chown", "-R", "10000:10000", archive])


def export_due(apply, old):
    return apply and bool(old) and time.localtime().tm_mday <= EXPORT_WEEK_DAYS


def export_sessions(report, apply):
    report.lines.append("3. Hermes sessions (export over 90d; nothing deleted)")
    now = time.time()
    files = find_files(f"{DATA_DIR}/sessions")
    old = [item for item in files if now - item[2] > SESSION_AGE]
    report.lines.append(f"   {len(files)} session files, {len(old)} over 90d ({human(sum(item[1] for item in old))})")
    if export_due(apply, old):
        archive_sessions(old)
        report.lines.append("   exported to archive/ (originals kept)")


def gigabytes(text):
    number = "".join(char for char in text if char.isdigit() or char == ".")
    unit = "".join(char for char in text if char.isalpha()).upper()
    return float(number) * UNITS_GB[unit]


def report_docker(report):
    report.lines.append("4./5. Docker (report only)")
    table = run(["sudo", "docker", "system", "df"])
    rows = run(["sudo", "docker", "system", "df", "--format", "{{.Type}}|{{.Reclaimable}}"])
    if table is None or rows is None:
        report.lines.append("   docker not readable")
        report.actions.append("docker is not readable by the cleanup job")
        return
    report.lines.extend("   " + line for line in table.splitlines())
    limits = {"Build Cache": CACHE_LIMIT_GB, "Images": IMAGES_LIMIT_GB}
    for row in rows.splitlines():
        kind, reclaimable = row.split("|", 1)
        size = reclaimable.split()[0]
        if kind in limits and gigabytes(size) > limits[kind]:
            report.actions.append(f"docker {kind.lower()} reclaimable {size}: operator or integrator may prune")


def report_clones(report):
    report.lines.append("6. clones (report only)")
    now = time.time()
    for name in sorted(os.listdir(CLONES_DIR)):
        path = os.path.join(CLONES_DIR, name)
        if not os.path.isdir(os.path.join(path, ".git")):
            continue
        state = repo_state(path)
        size, newest = tree_info(path)
        idle = (now - newest) / DAY
        keep = state[0] != 0 or state[1] != 0 or state[2] != 0
        verdict = "KEEP (open work)" if keep else "clean and pushed"
        report.lines.append(f"   {name} {human(size)} dirty={state[0]} unpushed={state[1]} stash={state[2]} idle={idle:.0f}d -> {verdict}")
        if not keep and idle > 14 and not is_open(path):
            report.actions.append(f"clone {name} is clean and pushed, idle {idle:.0f}d: deletion candidate")


def report_disk(report):
    usage = shutil.disk_usage("/")
    percent = usage.used * 100 / usage.total
    report.lines.append(f"Disk /: {human(usage.used)} of {human(usage.total)} ({percent:.0f}%)")
    if percent > DISK_LIMIT_PERCENT:
        report.actions.append(f"disk usage {percent:.0f}% (over {DISK_LIMIT_PERCENT}%)")


def write_last_run(apply, code, needed, deleted):
    stamp = datetime.datetime.now(datetime.timezone.utc).isoformat(timespec="seconds")
    mode = "APPLY" if apply else "DRY-RUN"
    text = f"time={stamp}\nmode={mode} deleted={deleted}\nACTION_NEEDED={needed} rc={code}\n"
    target = Path(__file__).resolve().with_name("last-run.txt")
    staging = target.with_name(".last-run.tmp")
    staging.write_text(text, encoding="utf-8")
    staging.chmod(0o644)
    os.replace(staging, target)


def apply_requested(argv):
    marker = Path(__file__).resolve().with_name("apply.enabled")
    return "--apply" in argv or ("--auto" in argv and marker.exists())


def collect(apply):
    report = Report()
    removed = clean_tmp(report, apply, pwd.getpwnam(AGENT_USER).pw_uid, TMP_DIR)
    rotate_logs(report, apply)
    export_sessions(report, apply)
    report_docker(report)
    report_clones(report)
    report_disk(report)
    return report, removed


def main(argv):
    apply = apply_requested(argv)
    try:
        report, removed = collect(apply)
    except Exception:
        write_last_run(apply, 1, "unknown", 0)
        raise
    needed = "yes" if report.actions else "no"
    print(f"MODE={'APPLY' if apply else 'DRY-RUN'}")
    print("\n".join(report.lines))
    if report.actions:
        print("PROPOSALS/ACTIONS:")
        print("\n".join("  - " + action for action in report.actions))
    write_last_run(apply, 0, needed, removed)
    print(f"ACTION_NEEDED={needed}")
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
