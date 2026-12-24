import os
import re

from walle_selfcare.shell import CommandError, note, run

LOW_VOLTAGE = 0x1 | 0x10000
LOW_VOLTAGE_NOW = 0x1
THERMAL = "sys/class/thermal/thermal_zone0/temp"
FAN = "sys/devices/platform/cooling_fan/hwmon/*/fan1_input"
EXT4_ERRORS = "sys/fs/ext4/*/errors_count"
RESETS = "proc/device-tree/chosen"
NO_GATEWAY = "00000000"


def number(path):
    """Args:
        path: file holding one whole number.

    Returns:
        The number, or None when the file is missing or holds something else.
    """
    try:
        return int(path.read_text(encoding="ascii"))
    except (OSError, ValueError):
        return None


def temperature(root):
    """Args:
        root: / on the Pi, a folder with stand-in files in a test.

    Returns:
        Degrees of the processor, or None.
    """
    value = number(root / THERMAL)
    return None if value is None else value / 1000


def fan(root):
    """Args:
        root: / or a folder with stand-in files.

    Returns:
        Turns per minute, or None: the firmware shows a fan only if it turned at the start.
    """
    return next((number(path) for path in sorted(root.glob(FAN))), None)


def throttled():
    """Returns:
        The bits of vcgencmd get_throttled, or None.
    """
    try:
        answer = run(["vcgencmd", "get_throttled"], 5, "")
    except CommandError as error:
        note(str(error))
        return None
    found = re.search(r"throttled=(0x[0-9a-fA-F]+)", answer)
    return int(found.group(1), 16) if found else None


def memory_free(root):
    """Args:
        root: / or a folder with stand-in files.

    Returns:
        Percent of the memory that is free for new work, or None.
    """
    try:
        text = (root / "proc/meminfo").read_text(encoding="ascii")
    except OSError:
        return None
    sizes = dict(re.findall(r"^(MemTotal|MemAvailable):\s+(\d+)", text, re.MULTILINE))
    if len(sizes) != 2 or not int(sizes["MemTotal"]):
        return None
    return round(100 * int(sizes["MemAvailable"]) / int(sizes["MemTotal"]), 1)


def disk_used(root, paths):
    """Args:
        root: / or a folder with stand-in files.
        paths: folders whose filesystems count.

    Returns:
        Percent used of the fullest one as df counts it, or None.
    """
    worst = None
    for path in paths:
        try:
            info = os.statvfs(root / path.lstrip("/"))
        except OSError as error:
            note(f"{path}: {error.strerror}")
            continue
        used = info.f_blocks - info.f_bfree
        if used + info.f_bavail:
            percent = 100 * used / (used + info.f_bavail)
            worst = percent if worst is None else max(worst, percent)
    return None if worst is None else round(worst, 1)


def disk_errors(root, pools):
    """Args:
        root: / or a folder with stand-in files.
        pools: mounted btrfs filesystems.

    Returns:
        Sum of the errors ext4 and btrfs counted themselves, or None when a pool does not
        answer.
    """
    counts = [number(path) for path in root.glob(EXT4_ERRORS)]
    total = sum(count for count in counts if count is not None)
    for pool in pools:
        try:
            answer = run(["btrfs", "device", "stats", pool], 10, "")
        except CommandError as error:
            note(str(error))
            return None
        total += sum(int(count) for count in re.findall(r"_errs\s+(\d+)", answer))
    return total


def boot(root):
    """Args:
        root: / or a folder with stand-in files.

    Returns:
        Id of this start and seconds since then.
    """
    name = (root / "proc/sys/kernel/random/boot_id").read_text(encoding="ascii")
    seconds = (root / "proc/uptime").read_text(encoding="ascii").split()[0]
    return name.strip().replace("-", ""), int(float(seconds))


def report(path):
    """Args:
        path: device tree property of four bytes, highest first.

    Returns:
        Its number, or None.
    """
    try:
        return int.from_bytes(path.read_bytes()[:4], "big")
    except OSError:
        return None


def resets(root):
    """Args:
        root: / or a folder with stand-in files.

    Returns:
        How the chip and its power part were last reset, each None when not told.
    """
    chosen = root / RESETS
    names = ("bootloader/rsts", "bootloader/pm_rsts")
    chip = next((v for n in names if (v := report(chosen / n)) is not None), None)
    return chip, report(chosen / "power/power_reset")


def gateway(root):
    """Args:
        root: / or a folder with stand-in files.

    Returns:
        Address of the first station on the way out he prefers, or None without a way.
    """
    try:
        lines = (root / "proc/net/route").read_text(encoding="ascii").splitlines()
    except OSError:
        return None
    routes = [line.split() for line in lines[1:]]
    ways = [
        (int(route[6]), route[2])
        for route in routes
        if len(route) > 7 and route[1] == route[7] == NO_GATEWAY != route[2]
    ]
    if not ways:
        return None
    return ".".join(str(part) for part in reversed(bytes.fromhex(min(ways)[1])))


def read(root, config):
    """Args:
        root: / or a folder with stand-in files.
        config: checked config of the Pi.

    Returns:
        One value per sensor; None where a sensor says nothing.
    """
    return {
        "temperature": temperature(root),
        "fan": fan(root),
        "throttled": throttled(),
        "memory_free": memory_free(root),
        "disk_used": disk_used(root, config["disk"]["paths"]),
        "disk_errors": disk_errors(root, config["disk"]["btrfs"]),
    }
