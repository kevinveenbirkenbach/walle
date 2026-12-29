#!/usr/bin/env python3
import signal
import socket
import sys

with socket.socket(socket.AF_UNIX) as end:
    end.bind(sys.argv[sys.argv.index("-L") + 1].partition(":")[0])
    end.listen()
    signal.pause()
