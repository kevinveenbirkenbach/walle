import json
import sys
import time
from pathlib import Path

PAUSE = 0.01


def seen_now():
    for name in ("cmdline", "environ"):
        for path in Path("/proc").glob(f"[0-9]*/{name}"):
            try:
                yield path.read_bytes().replace(b"\0", b" ").decode(errors="replace")
            except OSError:
                continue


def watch(notes, stop):
    """Args:
        notes: the file that gets each command line and each environment that ran meanwhile.
        stop: the file whose arrival ends the watch.
    """
    found = set()
    while not stop.exists():
        found.update(seen_now())
        time.sleep(PAUSE)
    notes.write_text(json.dumps(sorted(found)), encoding="utf-8")
    stop.unlink()


if __name__ == "__main__":
    watch(*map(Path, sys.argv[1:]))
