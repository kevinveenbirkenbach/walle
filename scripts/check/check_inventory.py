import argparse
import ipaddress
import sys

from inventory_values import (
    PLACEHOLDER,
    InventoryError,
    ansible_bool,
    as_flag,
    describe_rule,
    dig,
    entries,
    load,
    parse_size,
    policy,
    rules,
)

__all__ = ["PLACEHOLDER", "main"]

TERMINAL_RANK = {"sandbox": 0, "user": 1, "root": 2}
TERMINAL_ROLE_DEFAULTS = {"mode": "sandbox"}
SNAPSHOT_ROLE_DEFAULTS = {"required": True}
SHARED_ROLE_DEFAULTS = {"readonly": False}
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
KNOWN_DEVICE_KEYS = {"gid", "gpu", "unix_char", "usb", "hotplug", "wifi", "proxy"}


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

    def show(self, source):
        if self.lines:
            print(*self.lines, sep="\n")
        else:
            print(f"OK: {source} matches access.yml")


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


def compare_wifi(report, where, granted, allowed):
    if granted and not allowed:
        report.block(f"{where} names an adapter, access.yml allows none")
    elif allowed and not granted:
        report.warn(f"{where} names no adapter, access.yml allows one")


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


INSTANCES = ["applications", "svc-virt-incus", "services", "incus", "instances"]


def check_pi(report, access, data, source, instance_host):
    path = [*INSTANCES, instance_host]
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
    check_tunnel(report, source, data, access, instance.get("ipv4"))


TUNNEL_PATH = ("applications", "svc-net-wireguard", "networks", "provider")


def around_box(provider, ipv4):
    scope = provider.get("scope") or {}
    try:
        box = ipaddress.IPv4Address(str(ipv4))
        return any(
            box in ipaddress.IPv4Network(str(bridge["subnet"]))
            for bridge in scope.get("bridges") or []
        )
    except (AttributeError, KeyError, TypeError, ValueError):
        return False


def tunnel_profile(data):
    provider = data
    for key in TUNNEL_PATH:
        provider = provider.get(key) if isinstance(provider, dict) else None
    return provider if isinstance(provider, dict) else {}


def tunnel_egress(provider, access):
    names = {"cidr": "address", "proto": "protocol", "port": "port"}
    granted = [
        {name: rule.get(key) for name, key in names.items()}
        for rule in provider.get("lan_egress") or []
    ]
    allowed = [
        {**rule, "cidr": str(rule["cidr"]).removesuffix("/32")}
        for rule in access["network"]["lan_egress"]
    ]
    return granted, allowed


def check_tunnel(report, source, data, access, ipv4):
    provider = tunnel_profile(data)
    where = f"{source}: {'.'.join(TUNNEL_PATH)}"
    if "enabled" in provider and not isinstance(provider["enabled"], bool):
        report.block(
            f"{where}.enabled must be true or false without quotes; "
            "core accepts nothing else"
        )
    if provider.get("enabled") is not True:
        return
    for name in ("forwards", "lan_ports", "mesh"):
        if provider.get(name):
            report.block(f"{where}.{name} opens the box; access.yml grants none")
    if not around_box(provider, ipv4):
        report.block(f"{where}.scope does not hold the box, so it bypasses the tunnel")
    granted, allowed = tunnel_egress(provider, access)
    compare_rules(report, f"{where}.lan_egress", granted, allowed, "lan_egress")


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


def check_home(report, access, data, args):
    instances = dig(data, INSTANCES, args.pi)
    if args.home_host not in instances:
        report.warn(f"{args.pi}: instances.{args.home_host} is not there yet")
        return
    ways = load(args.home_lan) if args.home_lan else []
    instance = instances[args.home_host]
    where = f"{args.pi}: instances.{args.home_host}"
    box, network = access["home"]["box"], access["home"]["network"]
    for key in sorted(set(instance) - KNOWN_INSTANCE_KEYS):
        report.warn(f"{where}.{key} is unknown to this check")
    if instance.get("type") != box["type"]:
        report.block(f"{where}.type differs from access.yml home.box.type")
    compare_limits(report, where, instance.get("limits"), box["limits"])
    check_home_devices(report, where, instance.get("devices") or {}, network)
    for key in ("shared_directory", "volumes", "snapshot_certificate"):
        if instance.get(key):
            report.block(f"{where}.{key} is set; access.yml grants none")
    check_home_ways(report, where, instance.get("lan_egress") or [], ways)


def check_home_ways(report, where, used, ways):
    for way in used:
        if way not in ways or not str(way.get("cidr")).endswith("/32"):
            rule = describe_rule("lan_egress", way)
            report.block(f"{where}.lan_egress: {rule} was not allowed by the owner")


def check_home_devices(report, where, devices, network):
    for key in sorted(set(devices) - {"hotplug", "proxy"}):
        report.block(f"{where}.devices.{key} is not covered by access.yml home")
    if len(devices.get("hotplug") or []) > 1:
        report.block(f"{where}.devices.hotplug names more than the Zigbee stick")
    ends = f"{where}.devices.proxy"
    compare_rules(report, ends, devices.get("proxy"), network["proxies"], "proxy")


def check_boxes(report, access, data, args):
    check_pi(report, access, data, args.pi, args.instance_host)
    if args.home_host is not None:
        check_home(report, access, data, args)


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
    compare_set(
        report,
        f"{where}.devices.hotplug",
        entries(devices.get("hotplug"), "id"),
        entries(access_devices["hotplug"], "id"),
        "hotplug id",
    )
    compare_wifi(
        report,
        f"{where}.devices.wifi",
        devices.get("wifi"),
        policy(access_devices["wifi"]["enabled"], "devices.wifi.enabled"),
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
    compare_shared(
        report,
        f"{where}.shared_directory",
        instance.get("shared_directory"),
        access["storage"].get("shared_directory"),
    )
    compare_rules(
        report,
        f"{where}.volumes",
        instance.get("volumes"),
        access["storage"]["volumes"],
        "volume",
    )


def compare_shared(report, where, granted, allowed):
    if granted is None:
        return
    if allowed is None:
        report.block(f"{where} is set; access.yml grants none")
        return
    if not isinstance(granted, dict):
        report.block(f"{where} is no mapping, so it cannot be compared")
        return
    for key in sorted(set(granted) - {"source", "path", "readonly"}, key=str):
        report.block(f"{where}.{key} is unknown to access.yml")
    for key in ("source", "path"):
        if granted.get(key) != allowed[key]:
            report.block(f"{where}.{key} differs from access.yml")
    compare_shared_writing(report, where, granted, allowed)


def compare_shared_writing(report, where, granted, allowed):
    wanted = policy(allowed["readonly"], "storage.shared_directory.readonly")
    readonly = ansible_bool({**SHARED_ROLE_DEFAULTS, **granted}["readonly"])
    if wanted and not readonly:
        report.block(f"{where} is writable, access.yml says readonly")
    elif readonly and not wanted:
        report.warn(f"{where} is readonly, access.yml allows writing")


def check_instance(report, access, data, source):
    allowlist = dig(data, ["ROBOT_DEVICE_ALLOWLIST"], source)
    compare_set(
        report,
        f"{source}: ROBOT_DEVICE_ALLOWLIST",
        entries(allowlist, "path"),
        entries(access["devices"]["agent"]["allowlist"], "path"),
        "device",
    )
    compare_set(
        report,
        f"{source}: ROBOT_DEVICE_HOTPLUG",
        entries(dig(data, ["ROBOT_DEVICE_HOTPLUG"], source), "class"),
        entries(access["devices"]["agent"]["hotplug"], "class"),
        "hotplug class",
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
    mode = {**TERMINAL_ROLE_DEFAULTS, **terminal}["mode"]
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
    required = ansible_bool({**SNAPSHOT_ROLE_DEFAULTS, **snapshot}["required"])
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
    parser.add_argument("--pi")
    parser.add_argument("--instance")
    parser.add_argument("--instance-host", required=True)
    parser.add_argument("--home-host", help="the second box, when there is one")
    parser.add_argument("--home-lan", help="the ways that make setup-home opened")
    args = parser.parse_args(argv)
    if args.pi is None and args.instance is None:
        parser.error("name --pi, --instance or both")
    blocked = False
    try:
        access = load(args.access)
        checks = (
            (args.pi, lambda r, d: check_boxes(r, access, d, args)),
            (args.instance, lambda r, d: check_instance(r, access, d, args.instance)),
        )
        for source, check in [named for named in checks if named[0] is not None]:
            report = Report()
            check(report, load(source))
            report.show(source)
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
