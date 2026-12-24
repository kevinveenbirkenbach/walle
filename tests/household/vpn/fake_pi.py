from __future__ import annotations

import json
import os
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[3] / "scripts" / "household" / "vpn"))

import on_pi


class FakeWatch:
    def __init__(self, *_args: object):
        self.seen: set[str] = set()
        self.arrived: set[tuple[int, str, int]] = set()
        self.lost = False

    def __enter__(self) -> FakeWatch:
        return self

    def __exit__(self, *_exc: object) -> None:
        packets = json.loads(Path(os.environ["FAKE_PI"], "packets").read_text())
        self.seen, self.lost = set(packets["seen"]), packets["lost"]
        self.arrived = {tuple(one) for one in packets["arrived"]}


on_pi.INTERFACES = Path(os.environ["FAKE_PI"], "net")
on_pi.CONFIG = Path(os.environ["FAKE_PI"], "wg-provider.conf")
on_pi.CHAT_LIMIT = 0.1
on_pi.CHAT_PAUSE = 0.1
on_pi.Watch = FakeWatch
on_pi.own_address = lambda _bridge: "192.168.244.1"
sys.exit(on_pi.main(sys.argv[1:]))
