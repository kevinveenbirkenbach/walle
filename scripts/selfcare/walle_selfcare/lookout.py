import fcntl
import json
import os
import re
import time

from walle_selfcare.message import EVERY_WAY, request, send
from walle_selfcare.shell import CommandError, note, run

MOST = 4096
ASLEEP = 180
KINDS = {"alive": ("alive", "off", "restart"), "locked": ("locked",)}
WORDS = {
    "boot": re.compile(r"[0-9a-f]{32}"),
    "step": re.compile(r"cool|warm|hot|too hot|unknown"),
    "net": re.compile(r"ok|router|home|outside|second machine|unknown"),
    "cause": re.compile(r"heat|planned"),
}
FIELDS = {
    "alive": ("boot", "step", "net"),
    "off": ("boot", "cause"),
    "restart": ("boot", "cause"),
}
EMPTY = {
    "alive": None,
    "goodbye": None,
    "locked": None,
    "speaks": False,
    "told": None,
    "last": {},
    "checked": None,
    "awake": 0,
    "retry": 0,
}
UNLOCK = "Next step: run make unlock and type the disk passphrase."
BUTTON = f"Press the button on his computer. {UNLOCK}"
TEXTS = {
    "locked": f"walle is on and waits for his disk passphrase. {UNLOCK}",
    "heat": f"walle was too hot and switched himself off. Let him cool down. {BUTTON}",
    "off": f"walle was switched off on purpose. {BUTTON}",
    "restart": (
        "walle was restarted on purpose and did not come back. After every start he waits"
        f" for his disk passphrase. {UNLOCK}"
    ),
    "power": (
        "walle fell silent without a goodbye, and your home network still answers. So he"
        " has no power or he hangs. Next step: look at the lamp on his computer. If it is"
        " dark, check plug and power supply. If it is on, hold his button for ten seconds"
        " and press it again. Then run make unlock."
    ),
    "dark": (
        "walle fell silent without a goodbye, and your home network still answers. So he"
        " waits for his disk passphrase, has no power or hangs. Next step: run make unlock."
        " If it does not reach him, look at the lamp on his computer. If it is dark, check"
        " plug and power supply. If it is on, hold his button for ten seconds and press it"
        " again."
    ),
    "network": (
        "walle fell silent without a goodbye, and your home network does not answer either."
        " He may be fine, the router is not. Next step: restart the router. If your whole"
        " home is dark, wait for the power and then run make unlock."
    ),
    "unclear": (
        "walle fell silent without a goodbye. From here I cannot tell passphrase, power and"
        " network apart. Next step: run make unlock. If it does not reach him, look at the"
        " lamp on his computer. If it is dark, check plug and power supply. If it is on,"
        " restart the router."
    ),
}


class SignError(Exception):
    pass


class Memory:
    def __init__(self, path):
        """Args:
            path: file with the last signs; a lock beside it keeps two writers apart.
        """
        self.path = path

    def __enter__(self):
        self.lock = self.path.with_suffix(".lock").open("w", encoding="ascii")
        fcntl.flock(self.lock, fcntl.LOCK_EX)
        try:
            self.state = EMPTY | json.loads(self.path.read_text(encoding="utf-8"))
        except FileNotFoundError:
            self.state = dict(EMPTY)
        except ValueError as error:
            note(f"{self.path}: {error}; I begin anew")
            self.state = dict(EMPTY)
        return self.state

    def __exit__(self, kind, error, trace):
        if kind is None:
            fresh = self.path.with_suffix(".new")
            with fresh.open("w", encoding="utf-8") as file:
                json.dump(self.state, file)
                file.flush()
                os.fsync(file.fileno())
            fresh.replace(self.path)
        self.lock.close()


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
    if not isinstance(sign, dict) or sign.get("kind") not in FIELDS:
        raise SignError("kind")
    for field in FIELDS[sign["kind"]]:
        value = sign.get(field)
        if not isinstance(value, str) or not WORDS[field].fullmatch(value):
            raise SignError(field)
    return {key: sign[key] for key in ("kind", *FIELDS[sign["kind"]])}


def hear(state, sign, now):
    """Args:
        state: the memory, changed in place.
        sign: result of read_sign, or None for a sign from the boot stage.
        now: Unix time.
    """
    if sign is None:
        state.update(locked=now, speaks=True)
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
    if state["alive"]["net"] in ("router", "home"):
        return "network"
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
        The message that is due as (text, change of the memory once it is sent), or None.
    """
    if state["checked"] is not None and not 0 <= now - state["checked"] <= ASLEEP:
        state["awake"] = now
    state["checked"] = now
    since = silent_since(state)
    if since is None:
        return None
    told = state["told"]
    if told and state["alive"] and state["alive"]["at"] > told["at"]:
        same = state["alive"]["boot"] == told["boot"]
        way = (
            "He never was off, only the network did not carry him."
            if same
            else "Run make why to see what happened."
        )
        return f"walle is back. {way}", {
            "told": None,
            "last": state["last"] | {told["case"]: told["at"]},
        }
    if now - max(since, state["awake"]) < config["silent_minutes"] * 60:
        return None
    return fell_silent(state, config, now, since)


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
    if now < state["retry"]:
        return None
    name = case(state, config, now)
    last = state["last"].get(name)
    quiet = config["message"]["quiet_minutes"] * 60
    if not told and last is not None and 0 <= now - last < quiet:
        return None
    boot = state["alive"]["boot"] if state["alive"] else None
    clock = time.strftime("%H:%M", time.localtime(since))
    change = {"told": {"case": name, "at": now, "boot": boot}}
    return f"{TEXTS[name]} His last sign came at {clock}.", change


def watch(memory, config, token, now):
    """Args:
        memory: the Memory of this machine.
        config: checked config of the second machine.
        token: access token of the account that writes.
        now: Unix time.

    Returns:
        False when a message was due and could not be sent.
    """
    with memory as state:
        due = judge(state, config, now)
        if due is None:
            return True
        text, change = due
        try:
            send(request(config["message"], token, text, f"walle-{now}"), EVERY_WAY)
        except CommandError as error:
            note(f"message: {error}")
            state["retry"] = now + (config["sign_minutes"] + 1) * 60
            return False
        state.update(change)
        return True
