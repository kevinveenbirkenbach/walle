from __future__ import annotations

import json
import sys
from dataclasses import dataclass
from pathlib import Path

FILE = Path(__file__).resolve().parents[1] / "platforms.json"
FREE = "main"
COMPONENTS = (FREE, "non-free")


class PlatformError(Exception):
    pass


@dataclass(frozen=True)
class Platform:
    folder: str
    name: str
    core: str
    package: str
    component: str
    browser: str
    files: tuple[str, ...]

    def plays(self, name: str) -> bool:
        """Args:
            name: a file name.

        Returns:
            Whether its ending belongs to a game of this platform.
        """
        return Path(name).suffix.lower().removeprefix(".") in self.files


def load(path: Path, non_free: bool) -> dict[str, Platform]:
    """Args:
        path: the mapping file.
        non_free: also take the platforms whose emulator is not free software.

    Returns:
        The platforms by the name of their folder.

    Raises:
        PlatformError: the file is missing or an entry is malformed.
    """
    try:
        rows = json.loads(path.read_text(encoding="utf-8"))
        found = [Platform(folder=folder, **{**row, "files": tuple(row["files"])}) for folder, row in rows.items()]
    except OSError as error:
        raise PlatformError(f"the platform list {path} cannot be read ({error.strerror}); run install.sh again") from error
    except (ValueError, TypeError, KeyError, AttributeError) as error:
        raise PlatformError(f"the platform list {path} is malformed: {error}") from error
    for platform in found:
        if platform.component not in COMPONENTS:
            raise PlatformError(f"{path}: {platform.folder} names the component '{platform.component}'; use one of {', '.join(COMPONENTS)}")
    return {platform.folder: platform for platform in found if non_free or platform.component == FREE}


def games(roms: Path, platforms: dict[str, Platform]) -> list[Path]:
    """Args:
        roms: the folder of the games.
        platforms: the platforms to look at.

    Returns:
        Every file one of the platforms can play, sorted.
    """
    return sorted(
        path
        for platform in platforms.values()
        for path in (roms / platform.folder).glob("**/*")
        if path.is_file() and platform.plays(path.name)
    )


def _lines(what: str, chosen: list[Platform]) -> list[str]:
    if what == "folders":
        return [platform.folder for platform in chosen]
    wanted = "non-free" if what == "non-free-packages" else FREE
    return sorted({platform.package for platform in chosen if platform.component == wanted})


def main(argv: list[str]) -> int:
    """Args:
        argv: folders, packages or non-free-packages, then yes or no for the platforms that are not free software.

    Returns:
        0 once the list is printed, one entry per line.
    """
    if len(argv) != 2 or argv[0] not in ("folders", "packages", "non-free-packages") or argv[1] not in ("yes", "no"):
        sys.stderr.write("usage: platforms.py folders|packages|non-free-packages yes|no\n")
        return 2
    try:
        chosen = list(load(FILE, argv[1] == "yes").values())
    except PlatformError as error:
        sys.stderr.write(f"FAIL: {error}\n")
        return 1
    sys.stdout.write("".join(f"{line}\n" for line in _lines(argv[0], chosen)))
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
