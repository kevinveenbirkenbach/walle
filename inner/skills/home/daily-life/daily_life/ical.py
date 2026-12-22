import re
from dataclasses import dataclass

LINE_BYTES = 75
VALUE = r'(?:"[^"]*"|[^":;,]*)'
PROPERTY = re.compile(rf"([A-Za-z0-9-]+)((?:;[^=:;,]+={VALUE}(?:,{VALUE})*)*):(.*)", re.DOTALL)
PARAMETER = re.compile(rf";([^=:;,]+)=({VALUE}(?:,{VALUE})*)")
ESCAPED = re.compile(r"\\([\\;,nN])")


@dataclass(frozen=True)
class Property:
    params: dict
    value: str
    clear: bool = True

    @property
    def text(self):
        return ESCAPED.sub(lambda match: "\n" if match[1] in "nN" else match[1], self.value)


def escape(text):
    return re.sub(r"([\\;,])", r"\\\1", text).replace("\n", "\\n")


def unfold(data):
    # Exception: str.splitlines also cuts at characters a title may hold, such as U+2028.
    return [line for line in re.split(r"\r?\n", re.sub(r"\r?\n[ \t]", "", data)) if line]


def fold(line):
    parts, part, size = [], "", 0
    for char in line:
        width = len(char.encode())
        if size + width > LINE_BYTES:
            parts.append(part)
            part, size = " ", 1
        part += char
        size += width
    return "\r\n".join([*parts, part])


def join(lines):
    return "".join(f"{fold(line)}\r\n" for line in lines)


def name_of(line):
    return re.split("[:;]", line, maxsplit=1)[0].strip().upper()


def spans(lines, kind):
    """
    Args:
        lines: unfolded lines of a calendar object.
        kind: component to look for, such as VTODO.

    Returns:
        Start and end index of every such component, both edges included.
    """
    found, start = [], None
    for index, line in enumerate(lines):
        if line.upper() == f"BEGIN:{kind}":
            start = index
        elif line.upper() == f"END:{kind}" and start is not None:
            found.append((start, index))
            start = None
    return found


def whole(lines, span):
    """
    Args:
        lines: unfolded lines of a calendar object.
        span: start and end index of a component.

    Returns:
        True when every line in it can be read and every part in it that begins also ends.
    """
    parts = []
    for line in lines[span[0] + 1 : span[1]]:
        found, name = read(line), name_of(line)
        if name == "BEGIN":
            parts.append(found.value.upper())
        elif not found.clear or (name == "END" and (not parts or parts.pop() != found.value.upper())):
            return False
    return not parts


def own_lines(lines, span):
    depth = 0
    for index in range(span[0] + 1, span[1]):
        name = name_of(lines[index])
        depth += name == "BEGIN"
        if not depth:
            yield index
        depth -= name == "END"


def read(line):
    match = PROPERTY.fullmatch(line)
    if match is None:
        return Property({}, "", clear=False)
    return Property({key.upper(): value.strip('"') for key, value in PARAMETER.findall(match[2])}, match[3])


def components(data, kind):
    """
    Args:
        data: text of a calendar object.
        kind: component to look for.

    Returns:
        One dict per component, from property name to its first Property; parts such as alarms are left out.
        A Property is not clear when its line cannot be read or another line of that name says something else.
        A component that is not whole gets a CLASS nobody can read.
    """
    lines = unfold(data)
    result = []
    for span in spans(lines, kind):
        properties = {}
        for index in own_lines(lines, span):
            name, found = name_of(lines[index]), read(lines[index])
            first = properties.setdefault(name, found)
            if first.value != found.value or not found.clear:
                properties[name] = Property(first.params, first.value, clear=False)
        if not whole(lines, span):
            properties["CLASS"] = Property({}, "", clear=False)
        result.append(properties)
    return result


def public(component):
    """
    Args:
        component: properties of an event or a task.

    Returns:
        True when everybody may see it; a class nobody knows or can read counts as private.
    """
    if "CLASS" not in component:
        return True
    return component["CLASS"].clear and component["CLASS"].value.strip().upper() == "PUBLIC"


def change(data, kind, values):
    """
    Args:
        data: text of a calendar object.
        kind: component whose first copy changes.
        values: property name to new raw value.

    Returns:
        The text with these properties replaced and everything else as it was.
    """
    lines = unfold(data)
    span = spans(lines, kind)[0]
    old = {index for index in own_lines(lines, span) if name_of(lines[index]) in values}
    fresh = [f"{name}:{value}" for name, value in values.items()]
    head = [line for index, line in enumerate(lines[: span[0] + 1]) if index not in old]
    tail = [line for index, line in enumerate(lines) if index > span[0] and index not in old]
    return join([*head, *fresh, *tail])
