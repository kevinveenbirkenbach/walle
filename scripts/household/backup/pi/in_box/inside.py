from __future__ import annotations

import glob
import json
import os
import sqlite3
import subprocess
import sys
import time

SQLITE = b"SQLite format 3\x00"
CHAT = "state.db"
READY = 180
USER_SCHEMAS = "schemaname NOT IN ('pg_catalog', 'information_schema')"
ROWS = (
    "SELECT count(*), coalesce(sum((xpath('/row/c/text()', query_to_xml(format("
    "'SELECT count(*) AS c FROM %I.%I', schemaname, tablename), false, true, '')))[1]::text::bigint), 0) "
    f"FROM pg_tables WHERE {USER_SCHEMAS}"
)
NAMES = "SELECT datname FROM pg_database WHERE NOT datistemplate ORDER BY datname"


class Wrong(Exception):
    pass


def run(*args: str) -> str:
    done = subprocess.run(args, capture_output=True, text=True, check=False)
    if done.returncode != 0:
        raise Wrong(" ".join((done.stderr or done.stdout).split())[-200:])
    return done.stdout.strip()


def hold_containers() -> None:
    for path in glob.glob("/var/lib/docker/containers/*/hostconfig.json"):
        with open(path, encoding="utf-8") as source:
            settings = json.load(source)
        settings["RestartPolicy"] = {"Name": "no", "MaximumRetryCount": 0}
        with open(path, "w", encoding="utf-8") as out:
            json.dump(settings, out)


def start_docker() -> None:
    hold_containers()
    for unit in ("containerd.service", "docker.socket", "docker.service"):
        run("systemctl", "start", "--job-mode=ignore-dependencies", unit)
    for _ in range(READY):
        if subprocess.run(["docker", "info"], capture_output=True, check=False).returncode == 0:
            return
        time.sleep(1)
    raise Wrong("Docker did not start")


def postgres(container: str) -> tuple[str, int]:
    start_docker()
    names = run("docker", "ps", "-a", "--format", "{{.Names}}").splitlines()
    if container not in names:
        raise Wrong(f"the copy holds no database container {container}")
    run("docker", "start", container)
    psql = ("docker", "exec", container, "psql", "-U", "postgres", "-At", "-F", " ")
    ready = ("docker", "exec", container, "pg_isready", "-h", "127.0.0.1", "-U", "postgres")
    for _ in range(READY):
        if subprocess.run(ready, capture_output=True, check=False).returncode == 0:
            break
        time.sleep(1)
    else:
        raise Wrong(f"the database in {container} did not come up")
    tables = rows = 0
    databases = run(*psql, "-c", NAMES).splitlines()
    for name in databases:
        found, count = run(*psql, "-d", name, "-c", ROWS).split()
        tables, rows = tables + int(found), rows + int(count)
        run("docker", "exec", container, "pg_dump", "-U", "postgres", "-f", "/dev/null", name)
    if tables == 0:
        raise Wrong(f"the database in {container} holds no table")
    return f"{len(databases)} databases, {tables} tables, {rows} rows", rows


def is_own(path: str) -> bool:
    return os.path.isfile(path) and not os.path.islink(path)


def sqlite_files(data: str) -> list[str]:
    found = []
    for root, _, files in os.walk(data):
        for name in files:
            path = os.path.join(root, name)
            if not is_own(path):
                continue
            with open(path, "rb") as source:
                if source.read(len(SQLITE)) == SQLITE:
                    found.append(path)
    return found


def health(db: sqlite3.Connection) -> tuple[str, bool]:
    """Args:
        db: a database.

    Returns:
        ok or its first damage, and whether its indexes were checked too. An index can need a function that only the program of the database knows, such as
        parent_hash in the sync list of Nextcloud; then every page is checked, but not the indexes against the tables.
    """
    try:
        return db.execute("PRAGMA integrity_check").fetchone()[0], True
    except sqlite3.OperationalError as error:
        if not str(error).startswith("unknown function"):
            raise
        return db.execute("PRAGMA quick_check").fetchone()[0], False


def chats(data: str, question: str) -> tuple[str, int]:
    messages = partly = 0
    files = sqlite_files(data)
    if os.path.join(data, CHAT) not in files:
        raise Wrong(f"the copy holds no chat database {CHAT}")
    for path in files:
        db = sqlite3.connect(path)
        try:
            answer, whole = health(db)
            partly += not whole
            if answer != "ok":
                raise Wrong(f"{os.path.relpath(path, data)} is damaged: {answer[:120]}")
            if os.path.relpath(path, data) == CHAT:
                messages = db.execute(question).fetchone()[0]
        except sqlite3.Error as error:
            raise Wrong(f"{os.path.relpath(path, data)} cannot be read: {error}") from error
        finally:
            db.close()
    note = f" ({partly} without a look at the indexes)" if partly else ""
    return f"{len(files)} files intact{note}, {messages} chat messages", messages


def memory(data: str) -> tuple[str, int]:
    folder = os.path.join(data, "memories")
    if not os.path.isdir(folder):
        raise Wrong("the copy holds no folder memories")
    entries = 0
    for path in filter(is_own, glob.glob(f"{glob.escape(folder)}/*.md")):
        with open(path, encoding="utf-8") as source:
            text = source.read().strip()
        entries += len(text.split("\n§\n")) if text else 0
    return f"{entries} entries", entries


def skills(data: str) -> tuple[str, int]:
    paths = glob.glob(f"{glob.escape(data)}/skills/**/SKILL.md", recursive=True)
    found = [path for path in paths if is_own(path) and os.path.getsize(path) > 0]
    if not found:
        raise Wrong("the copy holds no skill")
    return f"{len(found)} skills", len(found)


def settings(data: str) -> tuple[str, int]:
    path = os.path.join(data, "config.yaml")
    if not os.path.isfile(path) or os.path.getsize(path) == 0:
        raise Wrong("the copy holds no settings file config.yaml")
    with open(path, encoding="utf-8") as source:
        keys = [line for line in source if line[:1].isalpha() and ":" in line]
    if not keys:
        raise Wrong("config.yaml holds no setting")
    return f"{len(keys)} groups", len(keys)


def main(data: str, container: str, question: str) -> None:
    checks = (
        ("Database", lambda: postgres(container)),
        ("Chats", lambda: chats(data, question)),
        ("Memory", lambda: memory(data)),
        ("Skills", lambda: skills(data)),
        ("Settings", lambda: settings(data)),
    )
    results = []
    for name, check in checks:
        try:
            results.append([name, True, *check()])
        except (Wrong, OSError, ValueError) as error:
            results.append([name, False, str(error), 0])
    print(json.dumps(results))


if __name__ == "__main__":
    main(sys.argv[1], sys.argv[2], sys.argv[3])
