import argparse
import re
import sys

import yaml

PLACEHOLDER = "<tagged value>"
TERMINAL_RANK = {"sandbox": 0, "user": 1, "root": 2}
SIZE_UNITS = {
    "": 1,
    "B": 1,
    "KB": 1000,
    "MB": 1000**2,
    "GB": 1000**3,
    "TB": 1000**4,
    "KIB": 1024,
    "MIB": 1024**2,
    "GIB": 1024**3,
    "TIB": 1024**4,
}
SIZE_PATTERN = re.compile(r"^\s*(\d+(?:\.\d+)?)\s*([A-Za-z]*)\s*$")
KNOWN_INSTANCE_KEYS = {
    "type",
    "image",
    "limits",
    "ipv4",
    "devices",
    "shared_directory",
    "volumes",
    "autostart",
    "nesting",
    "lan_egress",
    "snapshot_certificate",
}
KNOWN_DEVICE_KEYS = {"gid", "gpu", "unix_char", "usb", "proxy"}


class InventoryError(Exception):
    pass


class BlindLoader(yaml.SafeLoader):
    pass


def _blind(*_args):
    return PLACEHOLDER


BlindLoader.add_multi_constructor("!", _blind)
BlindLoader.add_constructor(None, _blind)


def load(path):
    """
    Args:
        path: file to read.

    Returns:
        The parsed document, every tagged value replaced by PLACEHOLDER.

    Raises:
        InventoryError: the file is missing or no valid YAML.
    """
    try:
        with open(path, encoding="utf-8") as handle:
            loader = BlindLoader(handle)
            try:
                return loader.get_single_data()
            finally:
                loader.dispose()
    except FileNotFoundError:
        raise InventoryError(f"{path} is missing") from None
    except yaml.YAMLError as exc:
        mark = getattr(exc, "problem_mark", None)
        where = f" at line {mark.line + 1}" if mark else ""
        raise InventoryError(f"{path} is no valid YAML{where}") from None


def dig(data, path, source):
    """
    Args:
        data: parsed document.
        path: list of keys.
        source: file name for the error message.

    Returns:
        The value at the key path.

    Raises:
        InventoryError: a key on the path is missing.
    """
    node = data
    for key in path:
        if not isinstance(node, dict) or key not in node:
            raise InventoryError(f"{source} has no {'.'.join(path)}")
        node = node[key]
    return node


def parse_size(value):
    """
    Args:
        value: int, float or string such as 6GiB, 500MB or 4.

    Returns:
        The number in base units, or None when it cannot be parsed.
    """
    if isinstance(value, bool):
        return None
    if isinstance(value, (int, float)):
        return value
    if not isinstance(value, str):
        return None
    match = SIZE_PATTERN.match(value)
    if not match:
        return None
    unit = SIZE_UNITS.get(match.group(2).upper())
    if unit is None:
        return None
    return float(match.group(1)) * unit


def entries(values, field):
    """
    Args:
        values: list of strings or of mappings holding field.
        field: key of a mapping entry, e.g. path or id.

    Returns:
        Set of strings.
    """
    result = set()
    for item in values or []:
        if isinstance(item, dict):
            item = item.get(field)
        result.add(str(item).lower() if field == "id" else str(item))
    return result


def rules(values):
    """
    Args:
        values: list of mappings.

    Returns:
        Dict from a hashable key to the entry without its reason key.
    """
    result = {}
    for item in values or []:
        if isinstance(item, dict):
            clean = {k: v for k, v in item.items() if k != "reason"}
            key = tuple(sorted((str(k), str(v)) for k, v in clean.items()))
        else:
            clean = {"value": item}
            key = (("value", str(item)),)
        result[key] = clean
    return result


def port_of(spec):
    return str(spec).rsplit(":", 1)[-1]


def describe_rule(kind, rule):
    if kind == "proxy":
        return f"listen port {port_of(rule.get('listen'))} connect port {port_of(rule.get('connect'))}"
    if kind == "lan_egress":
        return f"proto {rule.get('proto')} port {rule.get('port')}"
    return f"{kind} entry"


class Report:
    def __init__(self):
        self.lines = []

    def block(self, message):
        self.lines.append(f"BLOCK: {message}")

    def warn(self, message):
        self.lines.append(f"WARN: {message}")

    @property
    def blocked(self):
        return any(line.startswith("BLOCK:") for line in self.lines)


def compare_set(report, where, granted, allowed, label):
    for item in sorted(granted - allowed):
        report.block(f"{where}: {label} {item} is not in access.yml")
    for item in sorted(allowed - granted):
        report.warn(f"{where}: {label} {item} from access.yml is missing")


def compare_rules(report, where, granted, allowed, kind):
    granted_rules = rules(granted)
    allowed_rules = rules(allowed)
    for key in sorted(granted_rules.keys() - allowed_rules.keys()):
        report.block(
            f"{where}: {describe_rule(kind, granted_rules[key])} is not in access.yml"
        )
    for key in sorted(allowed_rules.keys() - granted_rules.keys()):
        report.warn(
            f"{where}: {describe_rule(kind, allowed_rules[key])} from access.yml is missing"
        )


def as_flag(value):
    """
    Args:
        value: the inventory value.

    Returns:
        True or False, or None when the value is no true or false.
    """
    if isinstance(value, bool):
        return value
    return {"true": True, "false": False}.get(str(value).strip().lower())


def ansible_bool(value):
    """
    Args:
        value: the inventory value.

    Returns:
        True only for what the bool filter turns into true, else False.
    """
    if isinstance(value, bool):
        return value
    if isinstance(value, str):
        value = value.lower()
    return value in ("yes", "on", "1", "true", 1)


def policy(value, key):
    """
    Args:
        value: the access.yml value.
        key: its key path, for the error message.

    Returns:
        The value.

    Raises:
        InventoryError: the value is no YAML boolean.
    """
    if not isinstance(value, bool):
        raise InventoryError(f"access.yml {key} must be true or false")
    return value


def compare_flag(report, where, granted, allowed):
    if granted is None:
        report.warn(f"{where} is not set; the role default applies")
        return
    flag = as_flag(granted)
    if flag is None:
        report.block(f"{where} is no true or false value, so it cannot be compared")
    elif flag and not allowed:
        report.block(f"{where} is true, access.yml says false")
    elif not flag and allowed:
        report.warn(f"{where} is false, access.yml says true")


def compare_limits(report, where, limits, allowed):
    limits = limits if isinstance(limits, dict) else {}
    for name in ("cpu", "memory", "disk"):
        key = f"{where}.limits.{name}"
        ceiling = parse_size(allowed.get(name))
        if name not in limits or limits[name] is None:
            report.block(
                f"{key} is not set, so unlimited; access.yml caps it at {allowed.get(name)}"
            )
            continue
        value = parse_size(limits[name])
        if value is None or ceiling is None:
            report.block(f"{key} cannot be compared with access.yml")
        elif value > ceiling:
            report.block(
                f"{key} {limits[name]} is above access.yml {allowed.get(name)}"
            )
        elif value < ceiling:
            report.warn(f"{key} {limits[name]} is below access.yml {allowed.get(name)}")


def check_pi(report, access, data, source, instance_host):
    path = [
        "applications",
        "svc-virt-incus",
        "services",
        "incus",
        "instances",
        instance_host,
    ]
    instance = dig(data, path, source)
    if not isinstance(instance, dict):
        raise InventoryError(f"{source} has no mapping at {'.'.join(path)}")
    where = f"{source}: instances.{instance_host}"
    for key in sorted(set(instance) - KNOWN_INSTANCE_KEYS):
        report.warn(f"{where}.{key} is unknown to this check")
    check_box(report, where, instance, access["box"])
    devices = instance.get("devices") or {}
    if not isinstance(devices, dict):
        raise InventoryError(f"{source} has no mapping at {'.'.join(path)}.devices")
    check_devices(report, where, devices, access)
    check_reach(report, where, instance, access)
    check_shared_ipv4(report, source, dig(data, path[:-1], source), instance_host)


def check_shared_ipv4(report, source, instances, instance_host):
    ipv4 = instances[instance_host].get("ipv4")
    if ipv4 is None:
        return
    for name, other in sorted(instances.items()):
        if (
            name != instance_host
            and isinstance(other, dict)
            and other.get("ipv4") == ipv4
        ):
            report.block(
                f"{source}: instances.{name} shares the box ipv4 {ipv4}; "
                "its rules would apply to the box"
            )


def check_box(report, where, instance, box):
    if instance.get("type") != box["type"]:
        report.block(f"{where}.type differs from access.yml box.type")
    if instance.get("image") != box["image"]:
        report.warn(f"{where}.image differs from access.yml box.image")
    compare_limits(report, where, instance.get("limits"), box["limits"])
    if instance.get("autostart") != box["autostart"]:
        report.warn(f"{where}.autostart differs from access.yml box.autostart")
    compare_flag(
        report,
        f"{where}.nesting",
        instance.get("nesting"),
        policy(box["nesting"]["enabled"], "box.nesting.enabled"),
    )
    compare_flag(
        report,
        f"{where}.snapshot_certificate",
        instance.get("snapshot_certificate"),
        policy(
            box["snapshot_certificate"]["enabled"], "box.snapshot_certificate.enabled"
        ),
    )


def check_devices(report, where, devices, access):
    access_devices = access["devices"]
    for key in sorted(set(devices) - KNOWN_DEVICE_KEYS):
        report.block(f"{where}.devices.{key} is not covered by access.yml")
    if "gid" not in devices or devices["gid"] is None:
        report.warn(f"{where}.devices.gid is not set")
    elif str(devices["gid"]) != str(access_devices["gid"]["value"]):
        report.block(f"{where}.devices.gid differs from access.yml devices.gid")
    compare_flag(
        report,
        f"{where}.devices.gpu",
        devices.get("gpu"),
        policy(access_devices["gpu"]["enabled"], "devices.gpu.enabled"),
    )
    compare_set(
        report,
        f"{where}.devices.unix_char",
        entries(devices.get("unix_char"), "path"),
        entries(access_devices["unix_char"], "path"),
        "device",
    )
    compare_set(
        report,
        f"{where}.devices.usb",
        entries(devices.get("usb"), "id"),
        entries(access_devices["usb"], "id"),
        "usb id",
    )
    compare_rules(
        report,
        f"{where}.devices.proxy",
        devices.get("proxy"),
        access["network"]["proxies"],
        "proxy",
    )


def check_reach(report, where, instance, access):
    compare_rules(
        report,
        f"{where}.lan_egress",
        instance.get("lan_egress"),
        access["network"]["lan_egress"],
        "lan_egress",
    )
    if instance.get("shared_directory") is not None:
        report.block(f"{where}.shared_directory is set; access.yml grants none")
    compare_rules(
        report,
        f"{where}.volumes",
        instance.get("volumes"),
        access["storage"]["volumes"],
        "volume",
    )


def check_instance(report, access, data, source):
    allowlist = dig(data, ["ROBOT_DEVICE_ALLOWLIST"], source)
    compare_set(
        report,
        f"{source}: ROBOT_DEVICE_ALLOWLIST",
        entries(allowlist, "path"),
        entries(access["devices"]["unix_char"], "path"),
        "device",
    )

    hermes = dig(data, ["applications", "web-app-hermes", "services", "hermes"], source)
    terminal = hermes.get("terminal") if isinstance(hermes, dict) else None
    check_terminal(
        report,
        f"{source}: applications.web-app-hermes.services.hermes.terminal",
        terminal if isinstance(terminal, dict) else {},
        access["rights"],
    )


def check_terminal(report, where, terminal, rights):
    allowed_mode = rights["terminal_mode"]["value"]
    mode = terminal.get("mode") or "sandbox"
    if mode not in TERMINAL_RANK:
        report.block(f"{where}.mode is no known mode")
        return
    if TERMINAL_RANK[mode] > TERMINAL_RANK[allowed_mode]:
        report.block(f"{where}.mode ranks above access.yml rights.terminal_mode")
    elif TERMINAL_RANK[mode] < TERMINAL_RANK[allowed_mode]:
        report.warn(f"{where}.mode ranks below access.yml rights.terminal_mode")
    if mode != "sandbox":
        snapshot = terminal.get("snapshot")
        check_snapshot(
            report,
            where,
            snapshot if isinstance(snapshot, dict) else {},
            policy(
                rights["terminal_snapshot_required"]["value"],
                "rights.terminal_snapshot_required.value",
            ),
        )


def check_snapshot(report, where, snapshot, allowed_required):
    required = ansible_bool(snapshot.get("required", True))
    if not required and allowed_required:
        report.block(
            f"{where}.snapshot.required is not true for the role, access.yml says true"
        )
    elif required and not allowed_required:
        report.warn(f"{where}.snapshot.required is true, access.yml says false")


def main(argv=None):
    """
    Args:
        argv: command line arguments; None reads sys.argv.

    Returns:
        1 when a widening blocks or an input is unusable, else 0.
    """
    parser = argparse.ArgumentParser(
        description="check inventory host_vars against access.yml"
    )
    parser.add_argument("--access", required=True)
    parser.add_argument("--pi", required=True)
    parser.add_argument("--instance", required=True)
    parser.add_argument("--instance-host", required=True)
    args = parser.parse_args(argv)
    blocked = False
    try:
        access = load(args.access)
        checks = (
            (args.pi, lambda r, d: check_pi(r, access, d, args.pi, args.instance_host)),
            (args.instance, lambda r, d: check_instance(r, access, d, args.instance)),
        )
        for source, check in checks:
            report = Report()
            check(report, load(source))
            for line in report.lines:
                print(line)
            if not report.lines:
                print(f"OK: {source} matches access.yml")
            blocked = blocked or report.blocked
    except InventoryError as exc:
        print(f"FAIL: {exc}", file=sys.stderr)
        return 1
    except (KeyError, TypeError, AttributeError) as exc:
        print(f"FAIL: unexpected structure ({type(exc).__name__})", file=sys.stderr)
        return 1
    return 1 if blocked else 0


if __name__ == "__main__":
    sys.exit(main())
