#!/usr/bin/env python3
"""Ensure Hermes desktop/browser tools run on the gateway host.

This is intentionally idempotent: it changes only bot_desktop.placement and
restarts Hermes only when the requested value changed.
"""
from __future__ import annotations

import argparse
import json
import subprocess
import sys
from typing import Sequence

KEY = "bot_desktop.placement"
TARGET = "gateway"


def run(command: Sequence[str]) -> str:
    result = subprocess.run(command, check=True, text=True, capture_output=True)
    return result.stdout.strip()


def hermes(*args: str) -> str:
    return run(["sudo", "docker", "exec", "hermes", "/opt/hermes/bin/hermes", *args])


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--check", action="store_true", help="check without changing anything")
    parser.add_argument("--apply", action="store_true", help="apply the gateway placement")
    parser.add_argument("--restart", action="store_true", help="restart Hermes after a change")
    args = parser.parse_args()

    current = hermes("config", "get", KEY, "--raw")
    changed = current != TARGET
    if args.check and args.apply:
        parser.error("--check and --apply are mutually exclusive")
    if args.apply and changed:
        hermes("config", "set", KEY, TARGET, "--force")
        if args.restart:
            run(["sudo", "docker", "restart", "hermes"])
    verified = hermes("config", "get", KEY, "--raw")
    print(json.dumps({"key": KEY, "before": current, "after": verified, "changed": changed and args.apply, "restart_requested": bool(args.restart and args.apply and changed)}, sort_keys=True))
    if verified != TARGET:
        print(f"verification failed: {KEY}={verified!r}", file=sys.stderr)
        return 1
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
