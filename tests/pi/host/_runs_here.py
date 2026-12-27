#!/usr/bin/env python3
import getopt
import os
import sys
from pathlib import Path

if Path(sys.argv[0]).name == "ssh":
    if "PI_HOME" in os.environ:
        os.environ["HOME"] = os.environ["PI_HOME"]
    _, words = getopt.getopt(sys.argv[1:], "Cnqtvo:")
    os.execvp("sh", ["sh", "-c", " ".join(words[1:])])
_, words = getopt.getopt(sys.argv[1:], "HSnu:")
os.execvp(words[0], words)
