from __future__ import annotations

import os
import re
import sys
from collections.abc import Iterator, Mapping
from pathlib import Path
from xml.sax.saxutils import escape, quoteattr

from tvgames import platforms, settings

STARTER = "/usr/bin/python3 -m tvgames.game"
START_WITH = {"Theme": ("string", "linear-es-de"), "ThemeVariant": ("string", "carousel")}
SHELL_WOULD_READ = re.compile(r"[`|\\\x00-\x1f\x7f]|%[A-Z]+%")
LINE = re.compile(r'^<(bool|int|float|string) name="([^"]+)" value="[^"]*" ?/>$')


class MenuError(Exception):
    pass


def _system(platform: platforms.Platform) -> str:
    endings = " ".join(f".{ending} .{ending.upper()}" for ending in platform.files)
    folder = escape(platform.folder)
    return (
        "  <system>\n"
        f"    <name>{folder}</name>\n"
        f"    <fullname>{escape(platform.name)}</fullname>\n"
        f"    <path>%ROMPATH%/{folder}</path>\n"
        f"    <extension>{escape(endings)}</extension>\n"
        f'    <command label="RetroArch">{STARTER} {folder} %ROM%</command>\n'
        f"    <platform>{folder}</platform>\n"
        f"    <theme>{folder}</theme>\n"
        "  </system>\n"
    )


def systems(chosen: Mapping[str, platforms.Platform]) -> str:
    """Args:
        chosen: the platforms the menu shows.

    Returns:
        The menu's platform list, which replaces its built-in one.
    """
    body = "".join(_system(platform) for platform in chosen.values())
    return f'<?xml version="1.0"?>\n<loadExclusive/>\n<systemList>\n{body}</systemList>\n'


def merged(current: str, wanted: Mapping[str, tuple[str, str]], start_with: Mapping[str, tuple[str, str]]) -> str:
    """Args:
        current: the menu's settings file, empty on the first start.
        wanted: kind and value by the name of the setting.
        start_with: the same for settings the household may change later; they only fill a gap.

    Returns:
        The same file with the wanted settings; every other setting stays as the household set it.
    """
    known = {match.group(2): line for line in current.splitlines() if (match := LINE.match(line.strip()))}
    kept = [line for name, line in known.items() if name not in wanted]
    missing = {name: setting for name, setting in start_with.items() if name not in known}
    own = [f"<{kind} name={quoteattr(name)} value={quoteattr(value)} />" for name, (kind, value) in {**missing, **wanted}.items()]
    return "\n".join(['<?xml version="1.0"?>', *kept, *own]) + "\n"


def _walk(top: Path) -> Iterator[tuple[str, list[str], list[str]]]:
    seen: set[str] = set()
    for here, folders, files in os.walk(top, followlinks=True):
        real = os.path.realpath(here)
        if real in seen:
            folders.clear()
            continue
        seen.add(real)
        yield here, folders, files


def _check_saves(platform: platforms.Platform, top: Path) -> None:
    first: dict[str, Path] = {}
    for here, _, files in _walk(top):
        for game in (Path(here, name) for name in files if platform.plays(name)):
            other = first.setdefault(game.stem.casefold(), game)
            if other != game:
                raise MenuError(f"{other} and {game} have the same name, so they would overwrite each other's saved game; rename one of them")


def check_names(roms: Path, chosen: Mapping[str, platforms.Platform]) -> None:
    """Args:
        roms: the folder of the games.
        chosen: the platforms the menu shows.

    Raises:
        MenuError: a name holds something which the menu hands to the shell as it is, or two games of a platform share a name and so a saved game.
    """
    for platform in chosen.values():
        for here, folders, files in _walk(roms / platform.folder):
            for name in (*folders, *files):
                if SHELL_WOULD_READ.search(name):
                    raise MenuError(f"{here}: the name {name!r} holds a backtick, a pipe, a backslash, a control character or a word like %THIS%; rename it")
        _check_saves(platform, roms / platform.folder)


def prepare(home: Path, environment: Mapping[str, str]) -> int:
    """Args:
        home: the home folder of the menu.
        environment: the process environment with the settings.

    Returns:
        How many games the menu will show.

    Raises:
        MenuError: there is no game to show, or a name is not safe to start.
    """
    roms = settings.folder(environment, "GAMES_ROMS_DIR")
    pictures = settings.folder(environment, "GAMES_PICTURES_DIR")
    settings.folder(environment, "GAMES_SAVES_DIR")
    chosen = platforms.load(platforms.FILE, settings.choice(environment, "GAMES_NON_FREE"))
    count = len(platforms.games(roms, chosen))
    if not count:
        raise MenuError(f"no game in {roms}; put your own games into {roms}/<platform>/, platforms are {', '.join(chosen)}")
    check_names(roms, chosen)
    wanted = {
        "ROMDirectory": ("string", str(roms)),
        "MediaDirectory": ("string", str(pictures)),
        "UIMode": ("string", "kiosk"),
        "ApplicationUpdaterFrequency": ("string", "never"),
    }
    lists, own = home / "ES-DE" / "custom_systems", home / "ES-DE" / "settings"
    lists.mkdir(parents=True, exist_ok=True)
    own.mkdir(parents=True, exist_ok=True)
    (lists / "es_systems.xml").write_text(systems(chosen), encoding="utf-8")
    target = own / "es_settings.xml"
    current = target.read_text(encoding="utf-8") if target.exists() else ""
    target.write_text(merged(current, wanted, START_WITH), encoding="utf-8")
    return count


def main() -> int:
    """Returns:
        0 when the menu can start, 1 when a folder, a setting or every game is missing or a name is not safe.
    """
    try:
        count = prepare(Path(settings.text(os.environ, "HOME")), os.environ)
    except (MenuError, platforms.PlatformError, settings.SettingsError, OSError) as error:
        sys.stderr.write(f"FAIL: {error}\n")
        return 1
    sys.stdout.write(f"{count} game(s) on the menu\n")
    return 0


if __name__ == "__main__":
    sys.exit(main())
