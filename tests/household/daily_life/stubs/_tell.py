#!/usr/bin/env python3
import json
import sys
import time
from pathlib import Path

here = Path(sys.argv[0]).parent
if (here / "slow").exists():
    time.sleep(3)
if (here / "silent").exists():
    sys.exit(1)
with open(here / "sent", "a", encoding="utf-8") as sent:
    print(json.dumps([sys.argv[1:], sys.stdin.read()]), file=sent)
if (here / "garbled").exists():
    sys.stdout.buffer.write(bytes([255]))
