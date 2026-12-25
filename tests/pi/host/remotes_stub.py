#!/usr/bin/env python3
"""Args:
    STUB_REMOTES: file with one remote per line, its name and its address, the way incus lists them.
"""

import os
import sys
from pathlib import Path

store = Path(os.environ["STUB_REMOTES"])
rows = [line.split(",") for line in store.read_text(encoding="utf-8").splitlines()]
match sys.argv[1:]:
    case ["remote", "list", "--format", "csv"]:
        for name, address in rows:
            print(f"{name},{address},incus,tls,NO,NO,NO")
    case ["remote", "add", name, address]:
        rows.append([name, address])
    case ["remote", "set-url", name, address]:
        (row,) = [row for row in rows if row[0].removesuffix(" (current)") == name]
        row[1] = address
store.write_text("".join(f"{name},{address}\n" for name, address in rows), encoding="utf-8")
