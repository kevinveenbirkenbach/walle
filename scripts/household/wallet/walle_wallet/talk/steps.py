import json
import math
import time

from ..networks import PRACTICE
from ..problem import Refused
from ..safe.store import read_json, write_json

ENTRY = "steps"
DAYS = 14
A_DAY = 86400
RECEIVE, PAY, RECOVERY = "receive", "pay", "recovery"
COINS = (RECEIVE, PAY, "wrong address", "too little money", "no way out", RECOVERY)
NEEDED = {"bitcoin": COINS, "lightning": (RECEIVE, PAY, RECOVERY), "handshake": COINS}


class Steps:
    """Args:
        settings: the settings of the wallet.
        vault: the vault. It keeps the steps when the box is lost.
    """

    def __init__(self, settings, vault):
        self.path = settings.state / "steps.json"
        self.counts = settings.stage == PRACTICE
        self.vault = vault

    def load(self):
        """Returns:
            When the practice began, each step that worked once, and whether the vault knows them all.
        """
        found = read_json(self.path)
        if found is None:
            kept = self.vault.read(ENTRY)
            found = {"began": time.time(), "done": {}, "kept": False} if kept is None else json.loads(kept)
        return found

    def note(self, coin, step):
        if not self.counts:
            return
        found = self.load()
        done = found["done"].setdefault(coin, [])
        if step not in done:
            done.append(step)
            found["kept"] = False
        write_json(self.path, found)

    def keep(self):
        found = read_json(self.path)
        if found is None or found["kept"]:
            return
        found["kept"] = True
        self.vault.put(ENTRY, json.dumps(found))
        write_json(self.path, found)


def missing(vault, now):
    """Args:
        vault: the vault with the entries of the practice.
        now: the time in seconds.

    Returns:
        One sentence for each thing that has to happen before real money.
    """
    kept = vault.read(ENTRY)
    if kept is None:
        return ["The practice has not begun: run make wallet-test."]
    found = json.loads(kept)
    lines = [
        f"{coin}: '{step}' has not worked yet."
        for coin, steps in NEEDED.items()
        for step in steps
        if step not in found["done"].get(coin, [])
    ]
    left = DAYS - (now - found["began"]) / A_DAY
    if left > 0:
        lines.append(f"The two weeks of practice are not over: {math.ceil(left)} days are left.")
    return lines


def need_practice(vault):
    lines = missing(vault, time.time())
    if lines:
        raise Refused("Real money has to wait. " + " ".join(lines))
