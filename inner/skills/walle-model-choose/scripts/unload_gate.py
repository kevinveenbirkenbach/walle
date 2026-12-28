import subprocess
import sys
from pathlib import Path

FAILURES = Path("/opt/data/private/model-unload.failures")
LOOK = "/usr/bin/python3 -B ~/.hermes/skills/charter/walle-model-choose/scripts/idle_unload.py"
LONGEST_LOOK = 100
TELL_AT = 3
USAGE = "Usage: unload_gate.py ROUTE... (the approved command that runs its last word in the box)"
TOLD = "FAIL: idle local models were not checked three times in a row. Run idle_unload.py in the box and read its error."


def is_done(route):
    """Args:
        route: the words of the approved route into the box. The fixed look is added as the last one.

    Returns:
        Whether the look ended well. Nothing that the route prints is passed on.
    """
    try:
        done = subprocess.run(
            [*route, LOOK], stdin=subprocess.DEVNULL, capture_output=True, timeout=LONGEST_LOOK, check=False
        )
    except (OSError, subprocess.TimeoutExpired):
        return False
    return done.returncode == 0


def counted(path):
    try:
        return int(path.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return 0


def main(route, path):
    """Args:
        route: the words of the approved route into the box.
        path: file with the number of failures in a row.

    Returns:
        Exit status: 1 for the third failure in a row, told once, else 0 without a word.
    """
    if not route:
        raise SystemExit(USAGE)
    failures = 0 if is_done(route) else counted(path) + 1
    path.write_text(str(failures), encoding="utf-8")
    if failures != TELL_AT:
        return 0
    print(TOLD, file=sys.stderr)
    return 1


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:], FAILURES))
