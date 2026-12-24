import fcntl
import json
import os
import re
import time
from collections import ChainMap

from walle_selfcare.message import EVERY_WAY, request, send
from walle_selfcare.shell import CommandError, note, run

MOST = 4096
LATEST = 2**32
ASLEEP = 180
BEAT = 360
KINDS = {"alive": ("alive", "off", "restart"), "locked": ("locked",)}
WORDS = {
    "boot": re.compile(r"[0-9a-f]{32}"),
    "step": re.compile(r"cool|warm|hot|too hot|unknown"),
    "net": re.compile(r"ok|router|home|outside|second machine|unknown"),
    "cause": re.compile(r"heat|planned"),
    "told": re.compile(r"yes|no"),
}
FIELDS = {
    "alive": ("boot", "step", "net"),
    "off": ("boot", "cause", "told"),
    "restart": ("boot", "cause", "told"),
}
SIGNS = {"alive": None, "goodbye": None, "locked": None, "speaks": False}
TOLD = {"told": None, "last": {}, "checked": None, "awake": 0, "retry": 0}
ENTRIES = {"alive": ("alive",), "goodbye": ("off", "restart")}
READABLE = 0o640
UNLOCK = "Next step: run make unlock and type the disk passphrase."
BUTTON = f"Press the button on his computer. {UNLOCK}"
LAMP = (
    "Dark: check plug and power supply. Red: he is off, press his button and run make"
    " unlock. Green: he is on, so check his network cable or Wi-Fi and restart the router."
    " Only if that does not help, press his button once and wait for red; if he stays green,"
    " hold it for ten seconds. Then press it again and run make unlock."
)
TEXTS = {
    "locked": (
        f"walle is on and waits for his disk passphrase. {UNLOCK} If it does not reach him,"
        " look whether he is still in his place."
    ),
    "heat": f"walle was too hot and switched himself off. Let him cool down. {BUTTON}",
    "off": f"walle was switched off on purpose. {BUTTON}",
    "restart": (
        "walle was restarted on purpose and did not come back. After every start he waits"
        f" for his disk passphrase. {UNLOCK}"
    ),
    "power": (
        "walle fell silent without a goodbye, and your router still answers. So he has no"
        " power, he hangs, or his own cable or Wi-Fi is gone. Next step: look at the lamp on"
        f" his computer. {LAMP}"
    ),
    "dark": (
        "walle fell silent without a goodbye, and your router still answers. So he waits for"
        " his disk passphrase, has no power, hangs, or his own cable or Wi-Fi is gone. Next"
        " step: run make unlock. If it does not reach him, look at the lamp on his computer."
        f" {LAMP}"
    ),
    "network": (
        "walle fell silent without a goodbye, and your router does not answer either. He may"
        " be fine, the router is not. Next step: restart the router. If your whole home is"
        " dark, wait for the power and then run make unlock."
    ),
    "unclear": (
        "walle fell silent without a goodbye. From here I cannot tell passphrase, power and"
        " network apart. Next step: run make unlock. If it does not reach him, look at the"
        f" lamp on his computer. {LAMP}"
    ),
}
FELT = {
    "warm": "he was hot",
    "hot": "he was very hot",
    "too hot": "he was too hot",
    "router": "he said that his router did not answer",
    "home": "he said that nobody else at home answered him",
}


class SignError(ValueError):
    pass


def load(path, empty):
    """Args:
        path: a file of this machine.
        empty: every key it may hold, with the value it has at first.

    Returns:
        Its content, or a copy of empty when the file is missing or damaged.
    """
    try:
        kept = json.loads(path.read_text(encoding="utf-8"))
        if not isinstance(kept, dict):
            raise SignError("no table")
        return {key: kept[key] if key in kept else empty[key] for key in empty}
    except FileNotFoundError:
        return dict(empty)
    except ValueError as error:
        note(f"{path}: {error}; I begin anew")
        return dict(empty)


class Memory:
    def __init__(self, path, empty):
        """Args:
            path: file only one account writes; a lock beside it keeps two writers apart.
            empty: SIGNS for the account that receives, TOLD for the one that writes messages.
        """
        self.path = path
        self.empty = empty

    def __enter__(self):
        self.lock = self.path.with_suffix(".lock").open("w", encoding="ascii")
        fcntl.flock(self.lock, fcntl.LOCK_EX)
        self.state = load(self.path, self.empty)
        return self.state

    def __exit__(self, kind, error, trace):
        try:
            if kind is None:
                self.save()
        finally:
            self.lock.close()

    def save(self):
        """Raises:
            OSError: the disk takes no memory; then nothing may be sent, it would come again.
        """
        fresh = self.path.with_suffix(".new")
        with fresh.open("w", encoding="utf-8") as file:
            os.fchmod(file.fileno(), READABLE)
            json.dump(self.state, file)
            file.flush()
            os.fsync(file.fileno())
        fresh.replace(self.path)


def read_sign(text):
    """Args:
        text: what came over the connection; it is not trusted.

    Returns:
        The checked sign.

    Raises:
        SignError: names the field that is missing or impossible.
    """
    try:
        sign = json.loads(text)
    except ValueError as error:
        raise SignError("no JSON") from error
    return checked(sign, list(FIELDS))


def checked(sign, kinds):
    """Args:
        sign: anything JSON can hold.
        kinds: the kinds that are possible here.

    Returns:
        The kind and its fields, without anything else.

    Raises:
        SignError: names the field that is missing or impossible.
    """
    if not isinstance(sign, dict) or sign.get("kind") not in kinds:
        raise SignError("kind")
    for field in FIELDS[sign["kind"]]:
        value = sign.get(field)
        if not isinstance(value, str) or not WORDS[field].fullmatch(value):
            raise SignError(field)
    return {key: sign[key] for key in ("kind", *FIELDS[sign["kind"]])}


def heard(path):
    """Args:
        path: file of the account that receives; what it holds is trusted as little as a sign.

    Returns:
        The signs, or none at all when one of them is impossible.
    """
    signs = load(path, SIGNS)
    try:
        for name, kinds in ENTRIES.items():
            entry = signs[name]
            if entry is not None:
                signs[name] = checked(entry, kinds) | {"at": entry.get("at")}
        times = [signs[name]["at"] for name in ENTRIES if signs[name] is not None]
        times += [] if signs["locked"] is None else [signs["locked"]]
        if not all(type(at) is int and 0 <= at < LATEST for at in times):
            raise SignError("time")
    except SignError as error:
        note(f"{path}: {error} is impossible; I believe none of it")
        return dict(SIGNS)
    return signs


def hear(state, sign, now):
    """Args:
        state: the memory, changed in place.
        sign: result of read_sign, or None for a sign from the boot stage.
        now: Unix time.
    """
    if sign is None:
        alive = state["alive"]
        runs = alive and not state["goodbye"] and now - alive["at"] <= BEAT
        state.update(locked=now, speaks=state["speaks"] or not runs)
        return
    entry = sign | {"at": now}
    if sign["kind"] != "alive":
        state["goodbye"] = entry
        return
    left = state["goodbye"]
    late = left and left["boot"] == sign["boot"] and now - left["at"] < ASLEEP
    if late:
        return
    state.update(alive=entry, goodbye=None, locked=None)


def router_answers(router):
    """Args:
        router: name of the home router.

    Returns:
        True when it answers one of three pings.
    """
    try:
        run(["ping", "-n", "-q", "-c", "3", "-W", "3", router], 15, "")
        return True
    except CommandError:
        return False


def case(state, config, now):
    """Args:
        state: the memory.
        config: checked config of the second machine.
        now: Unix time.

    Returns:
        The key in TEXTS that has a proof.
    """
    if waits(state, config, now):
        return "locked"
    left = state["goodbye"]
    if left:
        return "heat" if left["cause"] == "heat" else left["kind"]
    if not config["router"]:
        return "unclear"
    if not router_answers(config["router"]):
        return "network"
    return "power" if state["speaks"] else "dark"


def waits(state, config, now):
    """Args:
        state: the memory.
        config: checked config of the second machine.
        now: Unix time.

    Returns:
        True when signs from the boot stage still come in.
    """
    fresh = (2 * config["sign_minutes"] + 1) * 60
    return state["locked"] is not None and now - state["locked"] <= fresh


def silent_since(state):
    """Args:
        state: the memory.

    Returns:
        Unix time of the last sign of the running system, or None before the first.
    """
    times = [entry["at"] for entry in (state["alive"], state["goodbye"]) if entry]
    return max(times) if times else None


def judge(state, config, now):
    """Args:
        state: the memory, changed in place.
        config: checked config of the second machine.
        now: Unix time.

    Returns:
        The message that is due as (text, number, change of the memory once it is sent), or
        None. The number stays the same when the message is tried again.
    """
    if state["checked"] is not None and not 0 <= now - state["checked"] <= ASLEEP:
        state["awake"] = now
    state["checked"] = now
    since = silent_since(state)
    if since is None or now < state["retry"]:
        return None
    if state["told"] and state["alive"] and state["alive"]["at"] > state["told"]["at"]:
        return came_back(state)
    if now - max(since, state["awake"]) < patience(state, config):
        return None
    return fell_silent(state, config, now, since)


def came_back(state):
    """Args:
        state: the memory after a silence that was told.

    Returns:
        The message that he is back, in the form of judge.
    """
    told = state["told"]
    way = "Run make why to see what happened."
    if state["alive"]["boot"] == told["boot"]:
        way = "He never was off, but his signs did not arrive."
    change = {"told": None, "last": state["last"] | {told["case"]: told["at"]}}
    return f"walle is back. {way}", f"walle-back-{told['at']}", change


def patience(state, config):
    """Args:
        state: the memory.
        config: checked config of the second machine.

    Returns:
        Seconds of silence before a message; more when he already told his goodbye himself.
    """
    left = state["goodbye"]
    if left and left["told"] == "yes":
        return config["message"]["quiet_minutes"] * 60
    return config["silent_minutes"] * 60


def last_word(state, since):
    """Args:
        state: the memory.
        since: Unix time of the last sign.

    Returns:
        One sentence with its time and what he felt then.
    """
    clock = time.strftime("%H:%M", time.localtime(since))
    facts, alive = [f"His last sign came at {clock}"], state["alive"]
    if alive and not state["goodbye"]:
        facts += [FELT[alive[key]] for key in ("step", "net") if alive[key] in FELT]
    return f"{', '.join(facts)}."


def fell_silent(state, config, now, since):
    """Args:
        state: the memory.
        config: checked config of the second machine.
        now: Unix time.
        since: Unix time of the last sign.

    Returns:
        The message that is due with its change of the memory, or None.
    """
    told = state["told"]
    if told and (told["case"] == "locked" or not waits(state, config, now)):
        return None
    name = case(state, config, now)
    last = state["last"].get(name)
    quiet = config["message"]["quiet_minutes"] * 60
    if not told and last is not None and 0 <= now - last < quiet:
        return None
    boot = state["alive"]["boot"] if state["alive"] else None
    change = {"told": {"case": name, "at": now, "boot": boot}}
    return f"{TEXTS[name]} {last_word(state, since)}", f"walle-{name}-{since}", change


def watch(signs, memory, config, token, now):
    """Args:
        signs: result of heard; they are only read.
        memory: the Memory of what was told.
        config: checked config of the second machine.
        token: access token of the account that writes.
        now: Unix time.

    Returns:
        False when a message was due and could not be sent.
    """
    with memory as told:
        state = ChainMap(told, signs)
        due = judge(state, config, now)
        if due is None:
            return True
        text, number, change = due
        memory.save()
        try:
            send(request(config["message"], token, text, number), EVERY_WAY)
        except CommandError as error:
            note(f"message: {error}")
            state["retry"] = now + (config["sign_minutes"] + 1) * 60
            return False
        state.update(change)
        return True
