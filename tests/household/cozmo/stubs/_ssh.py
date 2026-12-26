#!/usr/bin/env python3
import socket
import sys
import time

if "-L" in sys.argv:
    listener = socket.socket(socket.AF_UNIX)
    listener.bind(sys.argv[sys.argv.index("-L") + 1].split(":")[0])
    time.sleep(60)
