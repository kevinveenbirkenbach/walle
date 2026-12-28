from inventory_values import parse_size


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


def check_pool(report, source, incus, disk):
    """
    Args:
        report: takes what is wrong.
        source: name of the file.
        incus: the incus service with its storage pool.
        disk: disk limit of the box.
    """
    where = f"{source}: storage_pool.size"
    pool = incus.get("storage_pool")
    size = pool.get("size") if isinstance(pool, dict) else None
    if size is None:
        report.warn(f"{where} is not set; the role default applies")
        return
    room, need = parse_size(size), parse_size(disk)
    if room is None:
        report.block(f"{where} cannot be compared with the disk limit of the box")
    elif need is not None and room < need:
        report.block(f"{where} {size} cannot hold the disk limit {disk} of the box")
