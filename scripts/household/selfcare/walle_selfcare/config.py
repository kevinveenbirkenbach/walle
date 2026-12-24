import re
import tomllib

NUMBER = (int, float)
MESSAGE = {"kind": str, "server": str, "room": str, "quiet_minutes": int}
PI = {
    "act": bool,
    "heat": {
        "warm_on": NUMBER,
        "warm_off": NUMBER,
        "hot_on": NUMBER,
        "hot_off": NUMBER,
        "too_hot_on": NUMBER,
        "too_hot_off": NUMBER,
        "too_hot_minutes": int,
    },
    "fan": {"fitted": bool, "needed_from": NUMBER, "minutes": int},
    "memory": {"low_percent": NUMBER, "minutes": int},
    "disk": {"paths": [str], "full_percent": NUMBER, "btrfs": [str]},
    "containers": {
        "pause": [str],
        "never": [str],
        "models": str,
        "waits": [int],
        "well_minutes": int,
    },
    "backup": {"units": [str], "containers": [str]},
    "network": {
        "router": str,
        "peers": [str],
        "ways": [str],
        "minutes": int,
        "say": [str],
    },
    "sign": {"target": str, "port": int},
    "why": {"silent_minutes": int},
    "message": MESSAGE,
}
LOOKOUT = {
    "silent_minutes": int,
    "sign_minutes": int,
    "router": str,
    "message": MESSAGE,
}
HOST = re.compile(r"[A-Za-z0-9][A-Za-z0-9.:-]*")
WAY = re.compile(r"[A-Za-z0-9][A-Za-z0-9._-]{0,14}")
CONTAINER = re.compile(r"[A-Za-z0-9][A-Za-z0-9_.-]{0,127}")
TARGET = re.compile(r"[a-z_][a-z0-9_-]*@[A-Za-z0-9][A-Za-z0-9.:-]*")
SERVER = re.compile(r"https://[A-Za-z0-9.-]+(:[0-9]{1,5})?")
ROOMS = {
    "matrix": re.compile(r"![A-Za-z0-9._=/+~-]+(:[A-Za-z0-9.:-]+)?"),
    "telegram": re.compile(r"-?[0-9]+"),
}


class ConfigError(Exception):
    pass


def fits(value, kind):
    """Args:
        value: a value of the file.
        kind: a type, a tuple of types, or a list holding the type of each item.

    Returns:
        True when the value has that type; true and false are no numbers.
    """
    if isinstance(kind, list):
        return isinstance(value, list) and all(fits(item, kind[0]) for item in value)
    if isinstance(value, bool):
        return kind is bool
    return isinstance(value, kind)


def compare(values, schema, place):
    """Args:
        values: the table as read.
        schema: key to type or to the schema of a table below.
        place: file and table for the error.

    Raises:
        ConfigError: names the key that is missing, unknown or of a wrong type.
    """
    for key in values:
        if key not in schema:
            raise ConfigError(f"{place}: {key} is unknown")
    for key, kind in schema.items():
        if key not in values:
            raise ConfigError(f"{place}: {key} is missing")
        if isinstance(kind, dict):
            if not isinstance(values[key], dict):
                raise ConfigError(f"{place}: [{key}] must be a table")
            compare(values[key], kind, f"{place} [{key}]")
        elif not fits(values[key], kind):
            raise ConfigError(f"{place}: {key} has the wrong type")


def require(condition, text):
    """Args:
        condition: what must hold.
        text: file, key and rule for the error.

    Raises:
        ConfigError: the condition does not hold.
    """
    if not condition:
        raise ConfigError(text)


def check_message(message, place):
    """Args:
        message: the table [message].
        place: file name for the error.

    Raises:
        ConfigError: names the key with an impossible value.
    """
    require(
        message["kind"] in ROOMS, f"{place}: [message] kind is not matrix or telegram"
    )
    require(
        SERVER.fullmatch(message["server"]),
        f"{place}: [message] server must look like https://name and end there",
    )
    require(
        ROOMS[message["kind"]].fullmatch(message["room"]),
        f"{place}: [message] room is no {message['kind']} room",
    )
    require(
        message["quiet_minutes"] >= 60, f"{place}: [message] quiet_minutes is below 60"
    )


def check_heat(heat, place):
    """Args:
        heat: the table [heat].
        place: file name for the error.

    Raises:
        ConfigError: a step ends above its start or the steps are out of order.
    """
    for step in ("warm", "hot", "too_hot"):
        require(
            heat[f"{step}_off"] < heat[f"{step}_on"],
            f"{place}: [heat] {step}_off must be lower than {step}_on",
        )
    for lower, higher in (("warm", "hot"), ("hot", "too_hot")):
        for edge in ("on", "off"):
            require(
                heat[f"{lower}_{edge}"] < heat[f"{higher}_{edge}"],
                f"{place}: [heat] {lower}_{edge} must be lower than {higher}_{edge}",
            )
    require(
        heat["too_hot_minutes"] > 0, f"{place}: [heat] too_hot_minutes is not positive"
    )


def check_containers(containers, place):
    """Args:
        containers: the table [containers].
        place: file name for the error.

    Raises:
        ConfigError: a protected container could be paused, or a list is impossible.
    """
    both = sorted(set(containers["pause"]) & set(containers["never"]))
    require(
        not both, f"{place}: [containers] {', '.join(both)} is in pause and in never"
    )
    for key in ("pause", "never"):
        for name in containers[key]:
            require(
                CONTAINER.fullmatch(name),
                f"{place}: [containers] {key} holds no container name: {name!r}",
            )
    require(
        containers["models"] == "" or CONTAINER.fullmatch(containers["models"]),
        f"{place}: [containers] models is no container name",
    )
    waits = containers["waits"]
    require(
        waits and waits[0] > 0 and waits == sorted(waits),
        f"{place}: [containers] waits must hold growing minutes",
    )


def check_network(config, place):
    """Args:
        config: the whole file of the Pi.
        place: file name for the error.

    Raises:
        ConfigError: names the address, way or target that cannot be one.
    """
    network, sign = config["network"], config["sign"]
    for peer in network["peers"]:
        require(
            HOST.fullmatch(peer), f"{place}: [network] peers holds no host: {peer!r}"
        )
    require(
        len(network["peers"]) != 1,
        f"{place}: [network] peers needs two devices or none; one may just be switched off",
    )
    require(network["ways"], f"{place}: [network] ways is empty")
    for way in network["ways"]:
        require(WAY.fullmatch(way), f"{place}: [network] ways holds no way: {way!r}")
    require(
        network["router"] == "" or HOST.fullmatch(network["router"]),
        f"{place}: [network] router is no address",
    )
    require(
        network["router"] or len(network["ways"]) == 1,
        f"{place}: [network] ways holds a second way, so router must name the home router",
    )
    require(
        sign["target"] == "" or TARGET.fullmatch(sign["target"]),
        f"{place}: [sign] target must look like user@host",
    )


def load(path, schema):
    """Args:
        path: TOML file.
        schema: PI or LOOKOUT.

    Returns:
        The checked values as nested dicts.

    Raises:
        ConfigError: the file is missing, no TOML, or holds an impossible value.
    """
    try:
        values = tomllib.loads(path.read_text(encoding="utf-8"))
    except OSError as error:
        raise ConfigError(f"{path}: {error.strerror}") from error
    except ValueError as error:
        raise ConfigError(f"{path}: {error}") from error
    compare(values, schema, path)
    check_message(values["message"], path)
    if schema is PI:
        check_heat(values["heat"], path)
        check_containers(values["containers"], path)
        check_network(values, path)
    else:
        require(
            values["router"] == "" or HOST.fullmatch(values["router"]),
            f"{path}: router is no host",
        )
        require(
            0 < values["sign_minutes"] < values["silent_minutes"],
            f"{path}: sign_minutes must be positive and below silent_minutes",
        )
    return values


def secret(path):
    """Args:
        path: file holding one secret.

    Returns:
        The secret without the line break.

    Raises:
        ConfigError: the file is missing or empty.
    """
    try:
        value = path.read_text(encoding="utf-8").strip()
    except OSError as error:
        raise ConfigError(f"{path}: {error.strerror}") from error
    require(value, f"{path}: is empty")
    return value
