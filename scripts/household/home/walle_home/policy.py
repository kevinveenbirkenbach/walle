from __future__ import annotations

import math
import re
import unicodedata
from dataclasses import dataclass
from pathlib import Path

import yaml

ALONE, ASK, NEVER = "alone", "ask", "never"
RULES = (ALONE, ASK, NEVER)
LAMP, SOCKET, SENSOR = "lamp", "socket", "sensor"
STAGES = ("lamps", "sockets")
STAGE_OF = {LAMP: "lamps", SOCKET: "sockets"}
MUST_BE_ON = "must be on"
GUARDS = ("fridge", MUST_BE_ON)
KEYS = {"version", "stages", "chat", "quiet", "devices"}
CHAT_KEYS = {"homeserver", "room", "agent", "residents"}
MAY_LACK = {"plugged_in", "hot", "guard", "standby"}
DEVICE_KEYS = {"name", "room", "rule", *MAY_LACK}
CLOCK = re.compile(r"([01][0-9]|2[0-3]):[0-5][0-9]")
MATRIX_ID = re.compile(r"@[^\s:]+:[^\s]+")
HOT_WORDS = frozenset(
    "oven stove hob cooker iron radiator boiler kettle toaster grill "
    "hotplate herdplatte microwave mikrowelle raclette fondue coffee kaffeemaschine waffle "
    "griddle hairdryer dryer sauna fireplace soldering espresso blanket hot "
    "straightener curler fön föhn frittöse fritteuse kamin kochplatte kochfeld lötkolben "
    "lockenstab tauchsieder warmhalteplatte".split()
)
HOT_ENDINGS = (
    "heater",
    "heating",
    "fryer",
    "fritteuse",
    "ofen",
    "herd",
    "kocher",
    "eisen",
    "grill",
    "trockner",
    "boiler",
    "heizung",
)
HOT_LAMPS = ("heat", "heiz", "infra", "wärmelampe", "rotlicht")
HOT_BEGINNINGS = (
    "bügel",
    "wasserkoch",
    "heiss",
    "herd",
    "ofen",
    "backofen",
    *HOT_LAMPS,
)
LIGHT = re.compile(r"\b(light|lights|lamp|lamps|bulb|spot|led)\b|licht|lampe|leucht")
LOCKS = re.compile(
    r"^(gate|latch|deadbolt|buzzer|barriere?)s?$"
    r"|^door|(?<!in)(?<!out)doors?$"
    r"|(?<![bcf])locks?$"
    r"|t(ü|ue)r(?!kis|kei)"
    r"|(?<![aiuckp])(?<!mo)(?<!ro)tor($|öff|oeff|antrieb|motor|steuer)"
    r"|^tore$|garagentor|schranken?$"
    r"|schl(oss|öss|oess|iess)|riegel|pforte"
    r"|opener|öffner|oeffner|einbruch|alarm|siren"
)
COOLS = re.compile(r"projector|projektor|beamer|printer|drucker")
SPOILS = re.compile(r"freez|fridge|refrigerator|k(ü|ue)hl|gefrier")
SEAM = re.compile(r"(?<=[a-zäöüß])(?=[A-ZÄÖÜ])")
HOT, LOCK = "hot", "lock"


class PolicyError(ValueError):
    pass


class _Loader(yaml.SafeLoader):
    pass


def _mapping(loader: _Loader, node: yaml.MappingNode) -> dict:
    keys = [loader.construct_object(key, deep=True) for key, _ in node.value]
    twice = sorted({str(key) for key in keys if keys.count(key) > 1})
    if twice:
        raise PolicyError(f"{', '.join(twice)} is listed twice")
    return loader.construct_mapping(node, deep=True)


_Loader.add_constructor(yaml.resolver.BaseResolver.DEFAULT_MAPPING_TAG, _mapping)


@dataclass(frozen=True)
class Entry:
    name: str
    room: str
    rule: str
    plugged_in: str
    hot: bool | None
    guard: str | None
    standby: float | None = None


@dataclass(frozen=True)
class Chat:
    homeserver: str
    room: str
    agent: str
    residents: frozenset[str]


@dataclass(frozen=True)
class Policy:
    stages: dict[str, bool]
    chat: Chat | None
    quiet: tuple[str, str]
    devices: dict[str, Entry]


def _words(text: str) -> list[str]:
    plain = unicodedata.normalize("NFKC", text)
    both = f"{plain} {SEAM.sub(' ', plain)}"
    return re.findall(r"[^\W\d_]+", both.casefold())


def _is_hot(word: str) -> bool:
    one = word.removesuffix("s")
    return (
        not HOT_WORDS.isdisjoint({word, one})
        or "heiz" in word
        or one.endswith(HOT_ENDINGS)
        or word.startswith(HOT_BEGINNINGS)
    )


def _meaning(words: list[str]) -> str | None:
    if any(LOCKS.search(word) for word in words):
        return LOCK
    return HOT if any(_is_hot(word) for word in words) else None


def means(text: str) -> str | None:
    """
    Args:
        text: what the owner says is plugged in or wired to a device.

    Returns:
        lock when a word names a door, a gate, a lock or an alarm, hot when one
        names something hot, or None.
    """
    return _meaning(_words(text))


def cools(text: str) -> bool:
    """
    Args:
        text: how the owner calls a device and what is plugged in.

    Returns:
        Whether a word names a projector or a printer, whose fan has to run on
        until it is cold.
    """
    return any(COOLS.search(word) for word in _words(text))


def spoils(text: str) -> bool:
    """
    Args:
        text: what the owner says is plugged in.

    Returns:
        Whether a word names a fridge or a freezer, whose food goes bad without
        power.
    """
    return any(SPOILS.search(word) for word in _words(text))


def sounds(kind: str, name: str) -> str | None:
    """
    Args:
        kind: lamp, socket or sensor.
        name: what the owner or the maker calls it.

    Returns:
        lock or hot when it switches such a thing, or None; the light of a stove
        or of a door does not, a sensor neither.
    """
    if kind == SENSOR:
        return None
    words = _words(name)
    if kind == LAMP and LIGHT.search(" ".join(words)):
        words = [word for word in words if word.startswith(HOT_LAMPS)]
    return _meaning(words)


def _exact(where: str, value: object, wanted: set[str], optional: set[str]) -> dict:
    if not isinstance(value, dict):
        raise PolicyError(f"{where} is no mapping")
    missing = sorted(wanted - optional - value.keys())
    unknown = sorted(str(key) for key in value.keys() - wanted)
    if missing:
        raise PolicyError(f"{where} lacks {', '.join(missing)}")
    if unknown:
        raise PolicyError(f"{where} has unknown keys: {', '.join(unknown)}")
    return value


def _text(where: str, value: object) -> str:
    if not isinstance(value, str) or not value.strip():
        raise PolicyError(f"{where} is no text")
    return value.strip()


def _stages(value: object) -> dict[str, bool]:
    stages = _exact("stages", value, set(STAGES), set())
    for name, state in stages.items():
        if not isinstance(state, bool):
            raise PolicyError(f"stages.{name} is not true or false")
    if stages["sockets"] and not stages["lamps"]:
        raise PolicyError("stages.sockets is true before stages.lamps")
    return dict(stages)


def _chat(value: object) -> Chat | None:
    if value is None:
        return None
    chat = _exact("chat", value, CHAT_KEYS, set())
    residents = chat["residents"]
    if not isinstance(residents, list) or not residents:
        raise PolicyError("chat.residents lists nobody")
    people = frozenset(_text("chat.residents", person) for person in residents)
    agent = _text("chat.agent", chat["agent"])
    for person in (*people, agent):
        if not MATRIX_ID.fullmatch(person):
            raise PolicyError("chat holds an entry that is no Matrix ID")
    if agent in people:
        raise PolicyError("chat.agent is also in chat.residents")
    homeserver = _text("chat.homeserver", chat["homeserver"]).rstrip("/")
    if not homeserver.startswith("https://"):
        raise PolicyError("chat.homeserver does not start with https://")
    return Chat(homeserver, _text("chat.room", chat["room"]), agent, people)


def _quiet(value: object) -> tuple[str, str]:
    quiet = _exact("quiet", value, {"from", "to"}, set())
    for name in ("from", "to"):
        if not isinstance(quiet[name], str) or not CLOCK.fullmatch(quiet[name]):
            raise PolicyError(f'quiet.{name} is no quoted time such as "22:00"')
    return quiet["from"], quiet["to"]


def _is_power(value: object) -> bool:
    number = isinstance(value, int | float) and not isinstance(value, bool)
    return number and 0 <= value < math.inf


def _entry(key: str, value: object) -> Entry:
    where = f"devices.{key}"
    entry = _exact(where, value, DEVICE_KEYS, MAY_LACK)
    if entry["rule"] not in RULES:
        raise PolicyError(f"{where}.rule is not one of {', '.join(RULES)}")
    hot = entry.get("hot")
    if hot is not None and not isinstance(hot, bool):
        raise PolicyError(f"{where}.hot is not true or false")
    guard = entry.get("guard")
    if guard is not None and guard not in GUARDS:
        raise PolicyError(f"{where}.guard is not one of {', '.join(GUARDS)}")
    standby = entry.get("standby")
    if standby is not None and not _is_power(standby):
        raise PolicyError(f"{where}.standby is no number of watts")
    plugged_in = entry.get("plugged_in")
    return Entry(
        name=_text(f"{where}.name", entry["name"]),
        room=_text(f"{where}.room", entry["room"]),
        rule=entry["rule"],
        plugged_in="" if plugged_in is None else _text(where, plugged_in),
        hot=hot,
        guard=guard,
        standby=standby,
    )


def parse(text: str) -> Policy:
    """
    Args:
        text: the policy file.

    Returns:
        The policy.

    Raises:
        PolicyError: a key is missing, unknown, listed twice or has a wrong value.
    """
    try:
        data = yaml.load(text, Loader=_Loader)
    except yaml.MarkedYAMLError as err:
        raise PolicyError(f"no valid YAML: {err.problem}") from err
    except yaml.YAMLError as err:
        raise PolicyError(f"no valid YAML: {err}") from err
    data = _exact("the file", data, KEYS, set())
    if data["version"] != 1:
        raise PolicyError("version is not 1")
    devices = {
        str(key): _entry(str(key), value)
        for key, value in _exact_devices(data["devices"]).items()
    }
    seen: set[tuple[str, str]] = set()
    for entry in devices.values():
        place = (entry.room.casefold(), entry.name.casefold())
        if place in seen:
            raise PolicyError(f"two devices are called {entry.name} in {entry.room}")
        seen.add(place)
    return Policy(
        stages=_stages(data["stages"]),
        chat=_chat(data["chat"]),
        quiet=_quiet(data["quiet"]),
        devices=devices,
    )


def _exact_devices(value: object) -> dict:
    if not isinstance(value, dict):
        raise PolicyError("devices is no mapping; an empty one is written {}")
    return value


def load(path: Path) -> Policy:
    """
    Args:
        path: the policy file.

    Returns:
        The policy.

    Raises:
        PolicyError: the file is missing or wrong; the message names it.
    """
    try:
        return parse(path.read_text(encoding="utf-8"))
    except OSError as err:
        raise PolicyError(f"{path} cannot be read: {err.strerror}") from err
    except PolicyError as err:
        raise PolicyError(f"{path}: {err}") from err


def locks(names: str, entry: Entry) -> bool:
    """
    Args:
        names: what its maker and Home Assistant call the device.
        entry: its line in the policy.

    Returns:
        Whether a word in it means a door, a gate, a lock or an alarm.
    """
    return means(f"{names} {entry.name} {entry.room} {entry.plugged_in}") == LOCK


def _barred(kind: str, label: str, entry: Entry) -> bool:
    return bool(
        entry.hot
        or means(entry.plugged_in)
        or sounds(kind, entry.name)
        or LOCK in (sounds(kind, label), sounds(kind, f"{entry.name} {entry.room}"))
    )


def rule_for(
    kind: str, forbidden: bool, label: str, maker: str, entry: Entry | None
) -> str:
    """
    Args:
        kind: lamp, socket or sensor, as Home Assistant sees the device.
        forbidden: the device locks, heats or guards something.
        label: what Home Assistant calls it. With a line it counts only when it names a door, a gate, a lock or an alarm.
        maker: what its maker calls it.
        entry: its line in the policy, None for a new device.

    Returns:
        alone, ask or never.
    """
    if forbidden or sounds(kind, maker):
        return NEVER
    if entry is None:
        return NEVER if sounds(kind, label) else ASK
    if _barred(kind, label, entry):
        return NEVER
    known = bool(entry.plugged_in) and entry.hot is not None
    if entry.rule == ALONE and kind == SOCKET and not known:
        return ASK
    return entry.rule


def switched_on(policy: Policy, kind: str) -> bool:
    """
    Args:
        policy: the policy.
        kind: lamp, socket or sensor.

    Returns:
        Whether the owner has switched on the stage of that kind.
    """
    return kind in STAGE_OF and policy.stages[STAGE_OF[kind]]
