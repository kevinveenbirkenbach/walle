#!/usr/bin/env python3
# Param: FAKE_WITNESS - file that gets one line of JSON per call: the name of the key and every place where its secret stood; its folder is searched like the processes
# Param: $@ - what ansible-vault encrypt_string gets; the secret comes on stdin and goes on to vault.sh
import json
import os
import subprocess
import sys
from pathlib import Path


def holds(path, secret):
    try:
        return secret in path.read_bytes()
    except OSError:
        return False


secret = sys.stdin.buffer.read()
places = [Path("/proc", each, name) for each in os.listdir("/proc") if each.isdigit() for name in ("cmdline", "environ")]
witness = Path(os.environ["FAKE_WITNESS"])
places += [each for each in witness.parent.rglob("*") if each.is_file()]
found = sorted({each.name for each in places if holds(each, secret)})
with witness.open("a", encoding="utf-8") as log:
    log.write(json.dumps({"key": sys.argv[-1], "seen": found}) + "\n")
subprocess.run([Path(__file__).with_name("vault.sh"), *sys.argv[1:]], input=secret, check=True)
