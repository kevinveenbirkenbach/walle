#!/usr/bin/env python3
"""Check Hermes desktop/browser placement on the gateway host.

Returns:
    Zero when the runtime placement is ``gateway``; otherwise one.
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
    args = parser.parse_args()
    if not args.check:
        parser.error("--check is required; placement is managed by services.hermes.bot_desktop.placement")

    current = hermes("config", "get", KEY, "--raw")
    print(json.dumps({"key": KEY, "inventory_key": "services.hermes.bot_desktop.placement", "current": current, "expected": TARGET}, sort_keys=True))
    if current != TARGET:
        print(f"check failed: {KEY}={current!r}; set services.hermes.bot_desktop.placement in the inventory", file=sys.stderr)
        return 1
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
