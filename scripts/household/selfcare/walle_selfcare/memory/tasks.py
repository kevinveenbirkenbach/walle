from pathlib import Path

from walle_selfcare.config import require
from walle_selfcare.memory import look, option, programs, table, use, words
from walle_selfcare.pi import sensors
from walle_selfcare.shell import CommandError, run

LIB = "usr/local/lib/walle-memory"
FILES = ("table.tsv", "place.sh", "stopped.sh", "start.sh")
START = "start-program"
SOON = 20
WHOLE = 60
LOADING = 300
WROTE = "The memory limits are switched on. Nothing restarts now; they begin with the next restart of the Pi."
GONE = "The start option of the memory limits is gone. Nothing restarts now."
NOT_THERE = "The start option of the memory limits was not there."
FREE = "No program has a limit of its own any more. The boxes keep theirs."
AGAIN = "Next step: run make diagnose-containers, then the same command again."


def enter(box):
    """Args:
        box: a box that runs.

    Returns:
        The words that start a command in it.
    """
    return ["incus", "exec", box.instance, "--project", box.project, "--"]


def put(start, root, limits):
    """Args:
        start: words that lead into a box, empty on the Pi.
        root: / of that system, a folder with stand-in files in a test.
        limits: place in the table whose limits it gets, or none.

    Raises:
        CommandError: the system did not take them.
    """
    here, there = Path(__file__).parent, root / LIB
    run([*start, "install", "-d", "-m", "0755", str(there)], SOON, "")
    for name in FILES:
        text = (here / name).read_text(encoding="utf-8")
        run([*start, "dd", "status=none", f"of={there / name}.next"], SOON, text)
        run([*start, "chmod", "0755", f"{there / name}.next"], SOON, "")
        run([*start, "mv", f"{there / name}.next", str(there / name)], SOON, "")
    run([*start, "bash", str(there / "place.sh"), limits], WHOLE, "")


def spread(place, wanted):
    """Args:
        place: holds root, instance and project of this Pi.
        wanted: True to give every program the limit of the table, False to take all limits away.

    Returns:
        True when every place took the change. A box that did not is named.

    Raises:
        CommandError: the Pi itself did not take it.
    """
    whole = True
    put([], place.root, "pi" if wanted else "none")
    running = use.boxes(place)
    for limits, box in table.INSIDE.items():
        if box not in running:
            if box == table.WALLE:
                print(f"The box walle lives in does not run, so nothing changed for the programs in it. {AGAIN}")
                whole = False
            continue
        try:
            put(enter(running[box]), Path("/"), limits if wanted else "none")
        except CommandError as error:
            print(f"The programs in the box {running[box].instance} did not get the change: {error}. {AGAIN}")
            whole = False
    return whole


def switch_on(place, store):
    """Args:
        place: holds root, instance and project of this Pi.
        store: the open value file.

    Raises:
        ConfigError: the start options cannot be read; then nothing has changed.
        OSError: they cannot be written; then nothing has changed either.
        CommandError: the Pi itself did not take the limits; the start options are as before.
    """
    is_new = option.switch_on(place.root)
    try:
        spread(place, True)
    except CommandError:
        if is_new:
            option.switch_off(place.root)
        raise
    boot, _ = sensors.boot(place.root)
    if is_new:
        store.put(option.WRITTEN, boot)
        if not option.works(place.root):
            print(WROTE)
            return
    elif store.get(option.WRITTEN) == option.OFF:
        store.put(option.WRITTEN, None)
    say(place, store)


def switch_off(place, store):
    """Args:
        place: holds root, instance and project of this Pi.
        store: the open value file.
    """
    gone = option.switch_off(place.root)
    store.put(option.WRITTEN, option.OFF)
    print(GONE if gone else NOT_THERE)
    if spread(place, False):
        print(FREE)


def start(place, _store):
    """Args:
        place: holds root, instance and project of this Pi and the program that stays off.
        _store: the open value file, not used.

    Raises:
        ConfigError: the table has no such program, or its box does not run.
        CommandError: it is not off, or it does not start.
    """
    rows = [row for row in table.rows() if row.kind == table.SERVICE and words.short(row) == place.program.rstrip("@-.")]
    require(rows, f"walle knows no program {place.program}; make memory shows the name of each one")
    before, root = [], place.root
    if rows[0].place in table.INSIDE:
        running, box = use.boxes(place), table.INSIDE[rows[0].place]
        require(box in running, f"the box of {place.program} does not run")
        before, root = enter(running[box]), Path("/")
    run([*before, "bash", str(root / LIB / "start.sh"), rows[0].program], LOADING, "")
    print(f"OK: {words.name(rows[0])} is on again")


def say(place, store):
    """Args:
        place: holds root, instance and project of this Pi.
        store: the open value file.
    """
    boot, _ = sensors.boot(place.root)
    seen = use.look(place)
    print(look.sentence(place, store, boot, seen)[0])
    for one in filter(look.is_smaller, seen):
        print(words.smaller(one))


def show(place, store):
    """Args:
        place: holds root, instance and project of this Pi.
        store: the open value file with the highest numbers of the last seven days.
    """
    seen = {programs.key(one.row): one for one in use.look(place)}
    kept, running = store.get(programs.MOST), use.boxes(place)
    print(words.line(("program", "takes now", "took at most", "may take")))
    for row in table.rows():
        name = programs.key(row)
        if row.kind == table.SYSTEM:
            continue
        most = list(kept[name].values()) if kept and name in kept else []
        now = "not known" if use.folders(place.root, running, row) else "not running"
        limit = f"{row.limit_mib} MiB"
        if name in seen:
            most.append(sum(seen[name].takes))
            now, limit = f"{most[-1]} MiB", words.told(seen[name].limits)
        print(words.line((words.short(row), now, f"{max(most)} MiB" if most else "not known", limit)))
    print(words.sums(use.total(place.root), seen.values()))
    say(place, store)


TASKS = {"limits": say, "limits-on": switch_on, "limits-off": switch_off, START: start, "memory": show}
