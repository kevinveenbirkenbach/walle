import re

import yaml

PLACEHOLDER = "<tagged value>"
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
