from __future__ import annotations

import os
import signal
import subprocess
import sys
import syslog
import time
from collections.abc import Callable, Mapping
from dataclasses import dataclass
from pathlib import Path

from tvgames import pads, platforms, settings

BASE = Path(__file__).resolve().parents[1] / "retroarch.cfg"
CORES = Path("/usr/lib/aarch64-linux-gnu/libretro")
MENU_ONLY = ("MESA_GL_VERSION_OVERRIDE",)
ENDED = "ended"
PAD_LOST = "pad lost"
STOPPED = "stopped"
TICK = 1.0
END_SECONDS = 15


class GameError(Exception):
    pass


@dataclass(frozen=True)
class Game:
    rom: Path
    core: Path
    saves: Path
    states: Path

    @property
    def resume(self) -> Path:
        return self.states / f"{self.rom.stem}.state.auto"

    @property
    def save(self) -> Path:
        return self.saves / f"{self.rom.stem}.srm"


def report(line: str) -> None:
    """Args:
        line: goes to the menu's own log and to the journal of the unit, which the menu's log does not reach.
    """
    sys.stderr.write(f"{line}\n")
    syslog.syslog(line.encode(errors="replace").decode())


class Watch:
    def __init__(self, count: Callable[[], int], grace: int) -> None:
        self.count = count
        self.grace = grace
        self.had_pad = count() > 0
        self.missing_since: float | None = None
        self.stop = False

    def verdict(self, now: float) -> str:
        """Args:
            now: a clock that only runs forward, in seconds.

        Returns:
            Why the game has to end now, or an empty text while it may go on.
        """
        if self.stop:
            return STOPPED
        if self.count() > 0:
            self.had_pad = True
            self.missing_since = None
        elif self.had_pad:
            if self.missing_since is None:
                self.missing_since = now
            if now - self.missing_since >= self.grace:
                return PAD_LOST
        return ""


def find(folder: str, rom: Path, environment: Mapping[str, str]) -> Game:
    """Args:
        folder: the platform, named like its folder.
        rom: the game file.
        environment: the process environment with the settings.

    Returns:
        The game with its emulator core, the shared folder for its saves and the menu's own folder for its resume point.

    Raises:
        GameError: the platform is unknown, the game, the core or the folder for saves is missing, or its saved game cannot be written.
    """
    known = platforms.load(platforms.FILE, settings.choice(environment, "GAMES_NON_FREE"))
    if folder not in known:
        raise GameError(f"no platform '{folder}'; known are {', '.join(known)}")
    if not rom.is_file():
        raise GameError(f"the game {rom} is missing; is its disk still plugged in?")
    core = CORES / known[folder].core
    if not core.is_file():
        raise GameError(f"the emulator {core} is missing; run install.sh again")
    saves = settings.folder(environment, "GAMES_SAVES_DIR") / folder
    if not saves.is_dir() or not os.access(saves, os.W_OK):
        raise GameError(f"the folder for saves {saves} is missing or cannot be written; run install.sh again")
    states = Path(settings.text(environment, "HOME")) / "states" / folder
    states.mkdir(parents=True, exist_ok=True)
    game = Game(rom=rom, core=core, saves=saves, states=states)
    if game.save.exists() and not os.access(game.save, os.R_OK | os.W_OK):
        raise GameError(f"the saved game {game.save} cannot be written, so nothing you play now would be kept; allow it with chgrp walle-games and chmod g+rw")
    return game


def write_config(game: Game, sound: str, target: Path) -> None:
    """Args:
        game: the game to start.
        sound: the ALSA device.
        target: the file to write.

    Raises:
        GameError: a value holds a character the emulator's configuration cannot carry.
    """
    values = {"savefile_directory": str(game.saves), "savestate_directory": str(game.states), "audio_device": sound}
    for key, value in values.items():
        if '"' in value or not value.isprintable():
            raise GameError(f"{key}: '{value}' holds a quote or a control character; rename it")
    lines = "".join(f'{key} = "{value}"\n' for key, value in values.items())
    target.write_text(BASE.read_text(encoding="utf-8") + lines, encoding="utf-8")


def drop_old_resume(game: Game) -> None:
    """Args:
        game: the game to start; a resume point older than its save would overwrite newer progress and is removed.
    """
    if game.resume.exists() and game.save.exists() and game.save.stat().st_mtime > game.resume.stat().st_mtime:
        game.resume.unlink()


def _written(resume: Path) -> int:
    return resume.stat().st_mtime_ns if resume.exists() else 0


def settle_resume(game: Game, before: int, reason: str, code: int) -> None:
    """Args:
        game: the game that ended.
        before: when its resume point was written before the game started, 0 without one.
        reason: why it ended.
        code: the emulator's exit code; above 0 it refused to start and played nothing.
    """
    if reason == ENDED and code <= 0:
        game.resume.unlink(missing_ok=True)
    elif _written(game.resume) != before:
        os.utime(game.resume)


def play(command: list[str], environment: Mapping[str, str], watch: Watch) -> tuple[str, int]:
    """Args:
        command: the emulator's command line.
        environment: its environment.
        watch: says when the game has to end.

    Returns:
        Why the game ended and the emulator's exit code.
    """
    child = subprocess.Popen(command, env=dict(environment))
    reason = ""
    while not reason:
        try:
            return ENDED, child.wait(timeout=TICK)
        except subprocess.TimeoutExpired:
            reason = watch.verdict(time.monotonic())
    child.terminate()
    try:
        return reason, child.wait(timeout=END_SECONDS)
    except subprocess.TimeoutExpired:
        child.kill()
        return reason, child.wait()


def run(folder: str, rom: Path, environment: Mapping[str, str]) -> int:
    """Args:
        folder: the platform, named like its folder.
        rom: the game file.
        environment: the process environment with the settings.

    Returns:
        0 when the game ended in order, else the emulator's exit code.
    """
    game = find(folder, rom, environment)
    config = Path(settings.text(environment, "XDG_RUNTIME_DIR")) / "retroarch.cfg"
    write_config(game, settings.text(environment, "GAMES_SOUND_DEVICE"), config)
    drop_old_resume(game)
    before = _written(game.resume)
    watch = Watch(lambda: len(pads.present(pads.NODES, pads.SYSTEM)), settings.seconds(environment, "GAMES_PAD_GRACE_SECONDS"))

    def stop(_number: int, _frame: object) -> None:
        watch.stop = True

    signal.signal(signal.SIGTERM, stop)
    clean = {key: value for key, value in environment.items() if key not in MENU_ONLY}
    reason, code = play(["retroarch", "--config", str(config), "-L", str(game.core), str(game.rom)], clean, watch)
    settle_resume(game, before, reason, code)
    report(f"{game.rom.name}: {reason}, exit code {code}")
    return abs(code) if reason == ENDED else 0


def main(argv: list[str]) -> int:
    """Args:
        argv: the platform and the game file.

    Returns:
        0 when the game ended in order. The menu ignores the number, so the reason goes to the journal.
    """
    if len(argv) != 2:
        sys.stderr.write("usage: python3 -m tvgames.game <platform> <game file>\n")
        return 2
    try:
        return run(argv[0], Path(argv[1]), os.environ)
    except (GameError, platforms.PlatformError, settings.SettingsError, OSError) as error:
        report(f"FAIL: {error}")
        return 1


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
