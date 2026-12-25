from __future__ import annotations

import argparse
import os
import signal
import socket
import sys
import threading
import time
from collections.abc import Callable
from dataclasses import dataclass
from datetime import datetime
from functools import partial
from pathlib import Path

from scripts.household.voice import config as settings
from scripts.household.voice import state
from scripts.household.voice.listener import Listener, Senses
from scripts.household.voice.panel import Button, Display, Light, Unwatched
from scripts.household.voice.services import Brain, Gateway, Household, ServiceError
from scripts.household.voice.sound import alone, cards
from scripts.household.voice.sound.guard import Guard, Kernel
from scripts.household.voice.sound.microphone import Microphone
from scripts.household.voice.sound.mouth import Mouth
from scripts.household.voice.sound.speaker import Speaker
from scripts.household.voice.turn import Tools
from scripts.household.voice.wake.spotter import Ear, ModelError, Spotter

ALIVE_SECONDS = 1.0
GUARD_SECONDS = 0.1
SCREEN_SETTINGS = Path("/etc/walle/screen.env")
VOICE_UNIT = Path("/etc/systemd/system/walle-voice.service")
ASK_FOR_GUESTS = ("/usr/local/bin/walle-guest", "absent")
SCREEN_IDLE = "SCREEN_IDLE_SECONDS"
GUEST_STAYS = "guest mode or another service keeps walle deaf; it has to end that itself"
STAYS_AFTER = "he also stays deaf after that, until somebody unmutes him"


def _log(text: str) -> None:
    sys.stdout.write(f"{text}\n")
    sys.stdout.flush()


def _tell_systemd(text: str) -> None:
    address = os.environ.get("NOTIFY_SOCKET")
    if address:
        with socket.socket(socket.AF_UNIX, socket.SOCK_DGRAM) as line:
            line.sendto(text.encode(), f"\0{address[1:]}" if address.startswith("@") else address)


@dataclass(frozen=True)
class Places:
    run_dir: Path
    keep_dir: Path
    config: Path

    def board(self) -> state.Board:
        """Returns:
            The state file every topic reads.
        """
        return state.Board(self.run_dir, state.now)

    def mute(self) -> state.Mute:
        """Returns:
            The mute file and its copy.
        """
        return state.Mute(self.board(), self.keep_dir)

    def settings(self) -> settings.Config:
        """Returns:
            The checked settings.

        Raises:
            ConfigError: a setting is missing or wrong.
        """
        return settings.load(self.config)


def _press(mute: state.Mute) -> None:
    try:
        if not mute.toggle():
            _log(f"{GUEST_STAYS}; {STAYS_AFTER}")
    except OSError as error:
        _log(f"the button could not unmute him, because {error.filename} cannot be removed: {error.strerror}")


def _light(config: settings.Config) -> Light:
    return Light(config.panel, config.sound.microphone, cards.ASOUND)


def _tools(config: settings.Config, mute: state.Mute) -> Tools:
    gateway = Gateway(config.speech)
    mouth = Mouth(gateway, Speaker(config.sound.speaker, cards.ASOUND))
    household = Household(config.orders.socket, time.monotonic)
    return Tools(config, gateway, Brain(config.agent), household, mouth, mute, _log, datetime.now)


def _listener(board: state.Board, tools: Tools, light: Light, display: Display) -> Listener:
    config = tools.config
    model = Path(config.wake.speech_model)
    Ear(model)
    senses = Senses(
        microphone=Microphone(config.sound.microphone, cards.ASOUND, cards.DEVICES),
        spotter=Spotter(Path(config.wake.model_dir), Path(config.wake.keywords)),
        new_ear=lambda: Ear(model).speech,
        light=light,
        display=display,
    )
    return Listener(senses, tools, board, time.monotonic)


def _stopped() -> threading.Event:
    stop = threading.Event()
    for number in (signal.SIGTERM, signal.SIGINT):
        signal.signal(number, lambda *_: stop.set())
    return stop


def _listen(places: Places) -> int:
    stop = _stopped()
    config = places.settings()
    tools = _tools(config, places.mute())
    board = places.board()
    board.recover()
    tools.mute.restore()
    light = _light(config)
    display = Display(config.panel, config.screen)
    listener = _listener(board, tools, light, display)
    light.start()
    display.start()
    button = Button(config.panel, lambda: _press(tools.mute), _log)
    button.start()
    told = 0.0
    _tell_systemd("READY=1")
    try:
        while not stop.is_set():
            listener.step()
            if time.monotonic() - told >= ALIVE_SECONDS:
                _tell_systemd("WATCHDOG=1")
                told = time.monotonic()
    finally:
        listener.close()
        button.end()
        display.end()
        light.end()
    return 0


def _guard_and(places: Places, more: Callable[[], None]) -> int:
    guard = Guard(places.mute(), Kernel(Path("/dev"), Path("/proc"), Path("/sys")), time.monotonic, _log)
    stop = _stopped()
    _tell_systemd("READY=1")
    while not stop.wait(GUARD_SECONDS):
        guard.step()
        more()
        _tell_systemd("WATCHDOG=1")
    return 0


def _guard(places: Places) -> int:
    return _guard_and(places, lambda: None)


def _keeper(places: Places) -> alone.Keeper:
    sheet = alone.Sheet(places.run_dir, state.now, VOICE_UNIT)
    return alone.Keeper(sheet, state.Mute(sheet, places.keep_dir), alone.Guests(ASK_FOR_GUESTS, time.monotonic), _log)


def _guard_alone(places: Places) -> int:
    keeper = _keeper(places)
    keeper.begin()
    try:
        return _guard_and(places, keeper.step)
    finally:
        keeper.end()


def _left(places: Places) -> int:
    _keeper(places).end()
    return 0


def _set_mute(places: Places) -> int:
    mute = places.mute()
    closed = mute.close()
    if mute.fault:
        sys.stderr.write(f"walle-voice: {mute.fault}\n")
    _log("walle is deaf" if closed else "nothing tells the other services that walle shall be deaf")
    return 0 if closed else 1


def _set_unmute(places: Places) -> int:
    places.board().mend()
    mute = places.mute()
    opened = mute.open()
    _log("walle may hear again" if opened else GUEST_STAYS)
    if not opened and mute.kept.exists():
        _log(f"somebody muted him too; {STAYS_AFTER}")
    return 0 if opened else 1


def _status(places: Places) -> int:
    sign = places.board().read()
    known = f"state {sign.state}" if sign.state in state.STATES else "no known state"
    _log(f"{known}, written by {sign.by if state.NAME.fullmatch(sign.by) else 'nobody known'}")
    _log("the mute file is there" if places.mute().on() else "the mute file is not there")
    return 0


def _settings(places: Places) -> int:
    _log(f"every setting is there; he waits on {places.settings().sound.microphone}")
    return 0


def _problem(attempt: Callable[[], object]) -> str:
    try:
        attempt()
    except (cards.Missing, ServiceError) as error:
        return str(error)
    return ""


def _stays_lit(config: settings.Config) -> None:
    if config.panel.light >= 0 or not SCREEN_SETTINGS.exists():
        return
    lines = [line.partition("=") for line in SCREEN_SETTINGS.read_text(encoding="utf-8").splitlines()]
    for value in (value.strip().strip('"') for name, _, value in lines if name.strip() == SCREEN_IDLE):
        if not value.isdecimal() or int(value) < config.screen.dark_seconds:
            raise cards.Missing(f"the screen goes black after {SCREEN_IDLE}={value}, but screen.dark_seconds is {config.screen.dark_seconds:g}, so he would hear without a sign")


def _attempts(config: settings.Config, tools: Tools) -> list[Callable[[], object]]:
    models = [config.speech.hear_model]
    if any(voice.engine == "gateway" for voice in config.voice.values()):
        models.append(config.speech.speak_model)
    return [
        partial(cards.number, config.sound.microphone, cards.ASOUND),
        partial(cards.number, config.sound.speaker, cards.ASOUND),
        *(partial(tools.gateway.stays_here, model) for model in models),
        tools.brain.may_only,
        partial(_stays_lit, config),
    ]


def _check(places: Places) -> int:
    config = places.settings()
    tools = _tools(config, places.mute())
    problems = [problem for problem in map(_problem, _attempts(config, tools)) if problem]
    for problem in problems:
        _log(f"FAIL: {problem}")
    if tools.mute.on():
        _log("NOTE: he is muted; unmute him with sudo walle-voice unmute")
    if not Path(config.orders.socket).is_socket():
        _log(f"NOTE: {config.orders.socket} is missing, so guest mode and the shopping list do not work by voice; install daily life for them")
    if not problems:
        _log("OK: sound cards, speech service and walle's API answer")
    return 1 if problems else 0


def _ended(places: Places) -> int:
    try:
        places.board().put(state.MUTED, again=False)
    finally:
        _light(places.settings()).off()
    return 0


COMMANDS = {
    "listen": (_listen, "wait for the wake word and answer; the service runs this"),
    "guard": (_guard, "let no program record while the mute file is there; walle-mute.service runs this as root"),
    "alone": (_guard_alone, "the same, and keep the state file as long as no voice is installed; walle-mute.service runs this in a home without a microphone"),
    "left": (_left, "say that nobody keeps the state file; systemd runs this after alone ended"),
    "mute": (_set_mute, "close the microphone until unmute, also after a restart"),
    "unmute": (_set_unmute, "open the microphone again"),
    "status": (_status, "print the shared state"),
    "settings": (_settings, "only read the settings and name the first wrong one"),
    "check": (_check, "look for the sound cards and ask both services"),
    "ended": (_ended, "say that nobody listens; systemd runs this after the service ended"),
}


def main(argv: list[str]) -> int:
    """Args:
        argv: folder every topic shares, folder that survives a restart, path of the settings, and one command.

    Returns:
        0 when the command took effect, 1 when it did not; a wrong word ends with 2 and the choices.
    """
    parser = argparse.ArgumentParser(prog="walle-voice", description="Let walle hear and speak in the room.")
    for name in ("run_dir", "keep_dir", "config"):
        parser.add_argument(name, type=Path)
    commands = parser.add_subparsers(dest="command", required=True)
    for name, (_, words) in COMMANDS.items():
        commands.add_parser(name, help=words)
    arguments = parser.parse_args(argv)
    try:
        return COMMANDS[arguments.command][0](Places(arguments.run_dir, arguments.keep_dir, arguments.config))
    except (settings.ConfigError, ServiceError, ModelError, Unwatched) as error:
        sys.stderr.write(f"walle-voice: {error}\n")
    except OSError as error:
        sys.stderr.write(f"walle-voice: {error.filename}: {error.strerror}\n")
    return 1


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
