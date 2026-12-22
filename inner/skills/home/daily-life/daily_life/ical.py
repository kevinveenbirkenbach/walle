import re
from dataclasses import dataclass

LINE_BYTES = 75
PROPERTY = re.compile(r'([A-Za-z0-9-]+)((?:;[^=:;,]+=(?:"[^"]*"|[^":;]*))*):(.*)', re.DOTALL)
PARAMETER = re.compile(r';([^=:;,]+)=("[^"]*"|[^":;]*)')
ESCAPED = re.compile(r"\\([\\;,nN])")


@dataclass(frozen=True)
class Property:
    params: dict
    value: str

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
    return re.split("[:;]", line, maxsplit=1)[0].upper()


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


def own_lines(lines, span):
    depth = 0
    for index in range(span[0] + 1, span[1]):
        name = name_of(lines[index])
        depth += name == "BEGIN"
        if not depth:
            yield index
        depth -= name == "END"


def components(data, kind):
    """
    Args:
        data: text of a calendar object.
        kind: component to look for.

    Returns:
        One dict per component, from property name to Property; parts such as alarms are left out.
    """
    lines = unfold(data)
    result = []
    for span in spans(lines, kind):
        properties = {}
        for index in own_lines(lines, span):
            if match := PROPERTY.fullmatch(lines[index]):
                params = {key.upper(): value.strip('"') for key, value in PARAMETER.findall(match[2])}
                properties.setdefault(match[1].upper(), Property(params, match[3]))
        result.append(properties)
    return result


def public(component):
    """
    Args:
        component: properties of an event or a task.

    Returns:
        True when everybody may see it; a class nobody knows counts as private, as the standard asks.
    """
    return "CLASS" not in component or component["CLASS"].value.strip().upper() == "PUBLIC"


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
