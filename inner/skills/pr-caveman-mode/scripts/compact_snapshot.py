#!/usr/bin/env python3
from __future__ import annotations

import argparse
import json
from pathlib import Path


def canonical(path: Path) -> str:
    return json.dumps(json.loads(path.read_text()), sort_keys=True, separators=(",", ":"))

def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("snapshot", type=Path)
    parser.add_argument("--previous", type=Path)
    args = parser.parse_args()
    current = canonical(args.snapshot)
    if args.previous and args.previous.exists() and current == canonical(args.previous):
        print("NO_CHANGE")
        return 0
    data = json.loads(current)
    for key in sorted(data):
        repo, number = key.rsplit("#", 1)
        item = data[key]
        print(
            f"PR {repo}#{number} | {item['state']} | "
            f"head={item['head'][:12]} | checks={item['checks']} | "
            f"comments={item['comments']} | reviews={item['reviews']} | "
            f"inline={item['review_comments']}"
        )
    return 0

if __name__ == "__main__":
    raise SystemExit(main())
