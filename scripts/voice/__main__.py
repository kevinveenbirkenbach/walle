from __future__ import annotations

import argparse
import os
import signal
import socket
import sys
import threading
import time
from datetime import datetime
from pathlib import Path

from scripts.voice import config as settings
from scripts.voice import state
from scripts.voice.listener import Listener, Senses
from scripts.voice.panel import Button, Light
from scripts.voice.services import Brain, Gateway, ServiceError
from scripts.voice.sound import cards
from scripts.voice.sound.microphone import Microphone
from scripts.voice.sound.mouth import Mouth
from scripts.voice.sound.speaker import Speaker
from scripts.voice.turn import Tools
from scripts.voice.wake.spotter import Ear, ModelError, Spotter

ALIVE_SECONDS = 1.0
GUEST_STAYS = "guest mode is on, so walle stays deaf; end guest mode first"


def _log(text: str) -> None:
    sys.stdout.write(f"{text}\n")
    sys.stdout.flush()


def _tell_systemd(text: str) -> None:
    address = os.environ.get("NOTIFY_SOCKET")
    if address:
        with socket.socket(socket.AF_UNIX, socket.SOCK_DGRAM) as line:
            line.sendto(text.encode(), f"\0{address[1:]}" if address.startswith("@") else address)


def _board(config: settings.Config) -> state.Board:
    return state.Board(Path(config.files.run_dir), state.now)


def _mute(config: settings.Config) -> state.Mute:
    return state.Mute(_board(config), Path(config.files.keep_dir))


def _press(mute: state.Mute) -> None:
    if not mute.toggle():
        _log(GUEST_STAYS)


def _light(config: settings.Config) -> Light:
    return Light(config.panel, config.sound.microphone, cards.ASOUND)


def _tools(config: settings.Config) -> Tools:
    gateway = Gateway(config.speech)
    mouth = Mouth(gateway, Speaker(config.sound.speaker, cards.ASOUND))
    return Tools(config, gateway, Brain(config.agent), mouth, _mute(config), _log, datetime.now)


def _listener(config: settings.Config, tools: Tools, light: Light) -> Listener:
    model = Path(config.wake.speech_model)
    Ear(model)
    senses = Senses(
        microphone=Microphone(config.sound.microphone, cards.ASOUND),
        spotter=Spotter(Path(config.wake.model_dir), Path(config.wake.keywords)),
        new_ear=lambda: Ear(model).speech,
        light=light,
    )
    return Listener(senses, tools, _board(config), time.monotonic)


def _listen(config: settings.Config) -> int:
    stop = threading.Event()
    for number in (signal.SIGTERM, signal.SIGINT):
        signal.signal(number, lambda *_: stop.set())
    tools = _tools(config)
    tools.mute.restore()
    light = _light(config)
    listener = _listener(config, tools, light)
    light.start()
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
        light.end()
    return 0


def _set_mute(config: settings.Config) -> int:
    mute = _mute(config)
    mute.close()
    _log(mute.fault or "walle is deaf")
    return 0


def _set_unmute(config: settings.Config) -> int:
    opened = _mute(config).open()
    _log("walle may hear again" if opened else GUEST_STAYS)
    return 0 if opened else 1


def _status(config: settings.Config) -> int:
    sign = _board(config).read()
    known = f"state {sign.state}" if sign.state in state.STATES else "no known state"
    _log(f"{known}, written by {sign.by if state.OWNER.fullmatch(sign.by.encode()) else 'nobody known'}")
    _log("the mute file is there" if _mute(config).on() else "the mute file is not there")
    return 0


def _settings(config: settings.Config) -> int:
    _log(f"every setting is there; he waits on {config.sound.microphone}")
    return 0


def _check(config: settings.Config) -> int:
    tools = _tools(config)
    problems = []
    for name in (config.sound.microphone, config.sound.speaker):
        try:
            cards.number(name, cards.ASOUND)
        except cards.Missing as error:
            problems.append(str(error))
    models = [config.speech.hear_model]
    models += [config.speech.speak_model] if any(voice.engine == "gateway" for voice in config.voice.values()) else []
    for model in models:
        try:
            tools.gateway.stays_here(model)
        except ServiceError as error:
            problems.append(str(error))
    try:
        tools.brain.client.json("/models", None)
    except ServiceError as error:
        problems.append(str(error))
    for problem in problems:
        _log(f"FAIL: {problem}")
    if tools.mute.on():
        _log("NOTE: he is muted; unmute him with sudo walle-voice unmute")
    if not problems:
        _log("OK: sound cards, speech service and walle's API answer")
    return 1 if problems else 0


def _ended(config: settings.Config) -> int:
    _board(config).put(state.MUTED)
    _light(config).off()
    return 0


COMMANDS = {
    "listen": (_listen, "wait for the wake word and answer; the service runs this"),
    "mute": (_set_mute, "close the microphone until unmute, also after a restart"),
    "unmute": (_set_unmute, "open the microphone again"),
    "status": (_status, "print the shared state"),
    "settings": (_settings, "only read the settings and name the first wrong one"),
    "check": (_check, "look for the sound cards and ask both services"),
    "ended": (_ended, "say that nobody listens; systemd runs this after the service ended"),
}


def main(argv: list[str]) -> int:
    """Args:
        argv: path of the config file and one command.

    Returns:
        0 when the command took effect, 1 when it did not; a wrong word ends with 2 and the choices.
    """
    parser = argparse.ArgumentParser(prog="walle-voice", description="Let walle hear and speak in the room.")
    parser.add_argument("config", type=Path, help="the TOML file with the settings")
    commands = parser.add_subparsers(dest="command", required=True)
    for name, (_, words) in COMMANDS.items():
        commands.add_parser(name, help=words)
    arguments = parser.parse_args(argv)
    try:
        return COMMANDS[arguments.command][0](settings.load(arguments.config))
    except (settings.ConfigError, ServiceError, ModelError) as error:
        sys.stderr.write(f"walle-voice: {error}\n")
    except OSError as error:
        sys.stderr.write(f"walle-voice: {error.filename}: {error.strerror}\n")
    return 1


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
