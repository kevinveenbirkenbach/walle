from pathlib import Path

from walle_grow.changes import files

HOMES = {"walle_guard": "scripts/pi/grow/walle_guard", "walle_grow": "inner/skills/care/walle-skill-grow/walle_grow"}
PAGES = {"settings.toml": "scripts/pi/grow/settings.toml", "places.toml": "inner/skills/care/walle-skill-grow/places.toml"}
AGED = "The program on your Pi or its settings differ from those on your main. Run: make grow-on"


class Program:
    def __init__(self, git, folder):
        """Args:
            git: repository of the Pi.
            folder: where this program is installed.
        """
        self.git = git
        self.folder = folder

    def aged(self, commit):
        """Args:
            commit: newest commit of the owner's main.

        Returns:
            What the owner does when the Pi works with another program or other settings than the owner's main holds, or "".
        """
        homes = tuple(f"{home}/" for home in HOMES.values())
        there = {path: one.blob for path, one in files(self.git, commit).items() if path.startswith(homes) or path in PAGES.values()}
        here = {f"{home}/{path}": blob for part, home in HOMES.items() for path, blob in self.installed(self.folder / part).items()}
        here |= {home: self.named(self.folder / name) for name, home in PAGES.items() if (self.folder / name).is_file()}
        return "" if here == there else AGED

    def installed(self, folder):
        """Args:
            folder: a part of this program.

        Returns:
            Every file of it, as path to the name git gives its content.
        """
        paths = [path for path in sorted(folder.rglob("*")) if path.is_file() and "__pycache__" not in path.parts]
        return {str(path.relative_to(folder)): self.named(path) for path in paths}

    def named(self, path: Path):
        """Args:
            path: a file.

        Returns:
            The name git gives its content.
        """
        return self.git.text("hash-object", "--stdin", given=path.read_bytes())
