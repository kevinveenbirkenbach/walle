import json
import sys
from pathlib import Path

from walle_selfcare.memory import table, use


def limits(place):
    """Args:
        place: pi, box or home.

    Returns:
        The limits in MiB the kernel of this machine knows for each program of that place, by its name.
    """
    here = {name: use.Box(use.GROUPS, name, name) for name in table.INSIDE.values()}
    rows = [row for row in table.rows() if row.place == place and row.kind in (table.GROUP, table.SERVICE)]
    return {row.program: [use.allowed(folder) for folder in use.folders(Path("/"), here, row)] for row in rows}


if __name__ == "__main__":
    json.dump(limits(sys.argv[1]), sys.stdout)
