from __future__ import annotations

import os
import re
import sys
import tempfile
from pathlib import Path

from ruamel.yaml import YAML

QUOTAS = ("applications", "svc-ai-litellm", "services", "litellm", "quotas")
STEP = 2


def _load(text: str) -> object:
    return YAML().load(text) or {}


def _indent(line: str) -> int:
    return len(line) - len(line.lstrip(" "))


def _inside(line: str, col: int) -> bool:
    """Args:
        line: a line after a key line.
        col: the key's column.

    Returns:
        Whether the line still belongs to the key's block: blank, deeper, or a
        list item written at the key's own column.
    """
    if not line.strip() or _indent(line) > col:
        return True
    return _indent(line) == col and line.lstrip(" ").startswith("- ")


def _end(lines: list[str], start: int) -> int:
    """Args:
        lines: the file's lines.
        start: index of a key line.

    Returns:
        The index after the key's block, without the blank lines that end it.
    """
    col = _indent(lines[start])
    end = start + 1
    while end < len(lines) and _inside(lines[end], col):
        end += 1
    while end > start + 1 and not lines[end - 1].strip():
        end -= 1
    return end


def _find(data: object, path: tuple[str, ...]) -> tuple[int, int] | None:
    """Args:
        data: the loaded document.
        path: the key path.

    Returns:
        Line index and column of the last key, or None when the path is missing.
    """
    node = data
    for part in path[:-1]:
        if not hasattr(node, "lc") or part not in node:
            return None
        node = node[part]
    if not hasattr(node, "lc") or path[-1] not in node:
        return None
    line, col = node.lc.key(path[-1])
    return line, col


def _child_col(data: object, path: tuple[str, ...], col: int) -> int:
    node = data
    for part in path:
        node = node[part]
    keys = list(node.keys()) if hasattr(node, "keys") else []
    return node.lc.key(keys[0])[1] if keys else col + STEP


def _shift(block: list[str], delta: int) -> list[str]:
    return [
        " " * (_indent(line) + delta) + line.lstrip(" ") if line.strip() else line
        for line in block
    ]


def _block_of(fragment: str, path: tuple[str, ...]) -> tuple[list[str], int]:
    lines = fragment.splitlines(keepends=True)
    line, col = _find(_load(fragment), path)
    return lines[line : _end(lines, line)], col


def put(text: str, fragment: str, path: tuple[str, ...]) -> str:
    """Args:
        text: the host_vars file.
        fragment: the wizard's YAML lines.
        path: the key whose block the fragment's block replaces or joins.

    Returns:
        The new file text.
    """
    block, block_col = _block_of(fragment, path)
    lines = text.splitlines(keepends=True)
    if lines and not lines[-1].endswith("\n"):
        lines[-1] += "\n"
    data = _load(text)
    found = _find(data, path)
    if found:
        line, col = found
        lines[line : _end(lines, line)] = _shift(block, col - block_col)
        return "".join(lines)
    depth = len(path) - 1
    while depth > 0 and _find(data, path[:depth]) is None:
        depth -= 1
    if depth:
        line, col = _find(data, path[:depth])
        lines[line] = re.sub(r":\s*\{\s*\}(?=\s*(#|$))", ":", lines[line])
        at, col = _end(lines, line), _child_col(data, path[:depth], col)
    else:
        at, col = len(lines), 0
    opened = []
    for part in path[depth:-1]:
        opened.append(" " * col + part + ":\n")
        col += STEP
    lines[at:at] = opened + _shift(block, col - block_col)
    return "".join(lines)


def providers(fragment: str, path: tuple[str, ...]) -> list[str]:
    node = _load(fragment)
    for part in path:
        if not hasattr(node, "get") or part not in node:
            return []
        node = node[part]
    return list(node.keys())


def merge(text: str, fragment: str) -> str:
    """Args:
        text: the host_vars file.
        fragment: the wizard's YAML lines with API and the litellm quotas.

    Returns:
        The file with every provider block of the fragment in place.
    """
    for provider in providers(fragment, ("API",)):
        text = put(text, fragment, ("API", provider))
    for provider in providers(fragment, QUOTAS):
        text = put(text, fragment, (*QUOTAS, provider))
    return text


def _check(text: str, fragment: str) -> list[str]:
    data, report = _load(text), []
    for provider in providers(fragment, ("API",)):
        api = data["API"][provider]
        keys = 1 + len(api.get("api_keys") or [])
        node = data
        for part in QUOTAS:
            node = node[part]
        quotas = len(node[provider])
        if quotas != keys:
            raise ValueError(f"{provider}: {keys} key(s) but {quotas} quota entr(ies)")
        report.append(f"{provider}: {keys} key(s), {quotas} quota entr(ies)")
    return report


def replace_file(target: Path, text: str) -> None:
    """
    Args:
        target: the file to replace; it keeps its mode, and a link stays a link.
        text: its new content.
    """
    target = target.resolve()
    handle, temp = tempfile.mkstemp(dir=target.parent, prefix=f".{target.name}.")
    try:
        with os.fdopen(handle, "w", encoding="utf-8", newline="") as out:
            out.write(text)
        os.chmod(temp, target.stat().st_mode & 0o777)
        os.replace(temp, target)
    finally:
        Path(temp).unlink(missing_ok=True)


def main(argv: list[str]) -> int:
    """Args:
        argv: the host_vars file and the fragment file.

    Returns:
        0 once the file is written and parses with every block in place.
    """
    target, fragment_path = Path(argv[0]), Path(argv[1])
    fragment = fragment_path.read_text(encoding="utf-8")
    text = merge(target.read_text(encoding="utf-8"), fragment)
    report = _check(text, fragment)
    replace_file(target, text)
    for line in report:
        sys.stdout.write(f"OK: {target}: {line}\n")
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
