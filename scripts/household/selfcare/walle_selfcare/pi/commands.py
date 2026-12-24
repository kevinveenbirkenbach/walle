import shutil

from walle_selfcare.config import ConfigError, require, secret
from walle_selfcare.message import EVERY_WAY, request, send
from walle_selfcare.pi import heat, network, sensors, words
from walle_selfcare.pi.box import SOON, Box, stamp
from walle_selfcare.pi.topics import Topics
from walle_selfcare.shell import CommandError, note, run

LATE = 900
ENDS = {
    "poweroff.target": "off",
    "halt.target": "off",
    "reboot.target": "restart",
    "kexec.target": "restart",
}
TOOLS = ("incus", "vcgencmd", "curl", "ping", "systemctl", "journalctl")


def row_of(store, boot):
    """Args:
        store: the open value file.
        boot: id of the present start.

    Returns:
        The last values of this start, or None.
    """
    row = store.last()
    return row if row and row["boot"] == boot else None


def alive(row, boot):
    """Args:
        row: result of row_of.
        boot: id of the present start.

    Returns:
        The sign of life for the second machine.
    """
    if row is None:
        return {"kind": "alive", "boot": boot, "step": "unknown", "net": "unknown"}
    net = "unknown" if row["net"] is None else row["net"]
    return {"kind": "alive", "boot": boot, "step": heat.NAMES[row["step"]], "net": net}


def lost_signs(store, boot):
    """Args:
        store: the open value file.
        boot: id of the present start.

    Returns:
        How many signs of this start in a row did not reach the second machine.
    """
    known = store.get("sign")
    return known["lost"] if known and known["boot"] == boot else 0


def first_sign(store, boot, up):
    """Args:
        store: the open value file.
        boot: id of the present start.
        up: seconds since the start.

    Returns:
        Seconds between the start and its first sign. Before that he may have waited for the
        passphrase, and that is no standstill.
    """
    first = store.get("first sign")
    if first is None or first["boot"] != boot:
        first = {"boot": boot, "up": up}
        store.put("first sign", first)
    return first["up"]


def sign(place, config, store, now):
    """Args:
        place: holds etc and root of this Pi.
        config: checked config of the Pi.
        store: the open value file.
        now: Unix time.

    Returns:
        True when the second machine took the sign, or when there is none.
    """
    boot, up = sensors.boot(place.root)
    row = row_of(store, boot)
    topics = Topics(store, config["message"], now)
    seen = row["up"] if row else first_sign(store, boot, up)
    stands = store.path is not None and up - seen > LATE
    topics.tell("watcher", stands, words.WATCHER)
    if stands:
        topics.deliver(secret(place.etc / "token"), config["network"]["ways"])
    if not config["sign"]["target"]:
        return True
    lost = lost_signs(store, boot)
    took = network.send_sign(place.etc, config, alive(row, boot))
    store.put("sign", {"boot": boot, "lost": 0 if took else lost + 1})
    return took


def ending():
    """Returns:
        off or restart while the system goes down, else None.
    """
    jobs = run(["systemctl", "list-jobs", "--plain", "--no-legend"], SOON, "")
    for line in jobs.splitlines():
        words_of_line = line.split()
        if len(words_of_line) > 2 and words_of_line[2] == "start":
            kind = ENDS.get(words_of_line[1])
            if kind:
                return kind
    return None


def goodbye(place, config, store, now):
    """Args:
        place: holds etc and root of this Pi.
        config: checked config of the Pi.
        store: the open value file.
        now: Unix time.
    """
    kind = ending()
    if kind is None:
        return
    boot, _ = sensors.boot(place.root)
    known = store.goodbye(boot)
    fresh = known and known["cause"] == "heat" and abs(now - known["at"]) < LATE
    cause = "heat" if fresh else "planned"
    store.add_goodbye(boot, now, kind, cause)
    if config["sign"]["target"]:
        told = "yes" if fresh and store.get("farewell") else "no"
        message = {"kind": kind, "boot": boot, "cause": cause, "told": told}
        network.send_sign(place.etc, config, message)


def release(place, store, now):
    """Args:
        place: holds instance and project of the box.
        store: the open value file.
        now: Unix time.

    Returns:
        True when nothing he paused is left paused. The state hot and the values go as well.
    """
    box = Box(place.instance, place.project)
    ours, left = store.get("paused"), []
    if ours is not None:
        asleep = [c["name"] for c in box.containers() if c["state"] == "paused"]
        left = [
            name
            for name in ours
            if name in asleep and not box.docker("unpause", name, SOON)
        ]
        store.put("paused", left)
    try:
        box.tell(False, stamp(now), {})
    except CommandError as error:
        note(f"cannot take the state hot back: {error}")
    return not left


def check_tools(place, config):
    """Args:
        place: holds etc of this Pi.
        config: checked config of the Pi.

    Raises:
        ConfigError: names the program or file that is missing.
    """
    tools = list(TOOLS)
    if config["disk"]["btrfs"]:
        tools.append("btrfs")
    if config["sign"]["target"]:
        tools.append("ssh")
        secret(place.etc / "sign_key")
    for tool in tools:
        require(shutil.which(tool), f"{tool} is not installed on the Pi")


def check(place, config, now):
    """Args:
        place: holds etc, root, instance and project of this Pi.
        config: checked config of the Pi.
        now: Unix time.

    Raises:
        ConfigError: names the first thing that does not work.
    """
    check_tools(place, config)
    values = sensors.read(place.root, config)
    needed = ("temperature", "throttled", "memory_free", "disk_used", "disk_errors")
    for name in needed:
        require(values[name] is not None, f"the sensor for {name} says nothing")
    for path in config["disk"]["paths"] + config["disk"]["btrfs"]:
        inside = place.root / path.lstrip("/")
        require(inside.is_dir(), f"[disk] {path} is no folder on the Pi")
    router = network.home_router(place.root, config["network"])
    require(
        router and network.answers(router), "the home router does not answer a ping"
    )
    if config["network"]["ways"] == [EVERY_WAY] and not config["network"]["say"]:
        note(
            "NOTE: [network] ways holds only default and say is empty, so a dead router"
            " silences his own message; the second machine still tells you"
        )
    names = [item["name"] for item in Box(place.instance, place.project).containers()]
    table = config["containers"]
    wanted = table["pause"] + ([table["models"]] if table["models"] else [])
    for name in wanted:
        require(name in names, f"[containers] {name} does not exist in the box")
    greet(place, config, now)


def greet(place, config, now):
    """Args:
        place: holds etc of this Pi.
        config: checked config of the Pi.
        now: Unix time.

    Raises:
        ConfigError: no way brought the test message to the owner.
    """
    token = secret(place.etc / "token")
    text = request(config["message"], token, words.HELLO, f"walle-hello-{now}")
    for way in config["network"]["ways"]:
        try:
            send(text, way)
            return
        except CommandError as error:
            note(f"test message over {way}: {error}")
    raise ConfigError("no way brought the test message to the owner")
