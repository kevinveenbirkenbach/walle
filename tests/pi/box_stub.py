#!/usr/bin/env python3
"""Args:
    STUB_LOG: file every call is appended to, with the name it was called by.
    STUB_RECAP: last line of a deploy, which is called as infinito.
"""

import os
import socket
import sys
import time
from pathlib import Path

name, words = Path(sys.argv[0]).name, sys.argv[1:]
with open(os.environ["STUB_LOG"], "a", encoding="utf-8") as log:
    log.write(f"{' '.join([name, *words])}\n")
if "-L" in words:
    with socket.socket(socket.AF_UNIX) as tunnel:
        tunnel.bind(words[words.index("-L") + 1].split(":")[0])
        time.sleep(60)
if name == "incus":
    print({"remote": "walle,https", "list": "walle-robot,RUNNING"}.get(words[0], ""))
if name == "infinito":
    print(f"PLAY RECAP\n{os.environ['STUB_RECAP']}")
