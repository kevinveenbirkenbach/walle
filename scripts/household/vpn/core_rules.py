#!/usr/bin/env python3
# Param: stdin - core's firewall table for the box, as nft lists it on the Pi
from __future__ import annotations

import re
import sys

TUNNEL = '"wg-provider"'
WALL = re.compile(r"\b[io]ifname != .*\bdrop\b")
PRIVATE = re.compile(r"\bip daddr .*\bdrop\b")
BOX = re.compile(r"\biifname (\S+) oifname != ")


def _matches(pattern: re.Pattern[str], lines: list[str]) -> list[int]:
    return [number for number, line in enumerate(lines) if pattern.search(line)]


def lets_into_tunnel(table: str) -> bool:
    """
    Args:
        table: What nft lists.

    Returns:
        Whether the box gets into the tunnel and to the name server behind it.
    """
    lines = table.splitlines()
    walls = _matches(WALL, lines)
    if not walls or any(TUNNEL not in lines[number] for number in walls):
        return False
    private = min(_matches(PRIVATE, lines), default=None)
    if private is None:
        return True
    before = "\n".join(lines[:private])
    boxes = BOX.findall(table)
    passages = [f"iifname {box} oifname {TUNNEL} accept" for box in boxes]
    return bool(passages) and all(passage in before for passage in passages)


if __name__ == "__main__":
    sys.exit(0 if lets_into_tunnel(sys.stdin.read()) else 1)
