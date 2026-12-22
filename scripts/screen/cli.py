from __future__ import annotations

import argparse
import os
import sys
import time
from collections.abc import Mapping
from dataclasses import replace

from scripts.screen import config as settings
from scripts.screen import control, projector, reach
from scripts.screen.kiosk import photos

CARD_LIMIT = 120
UNPLUGGED = "unplugged"


class Refusal(Exception):
    pass


def _parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(prog="walle-screen", description="Switch what the projector shows. Without a command it prints what is on.")
    commands = parser.add_subparsers(dest="command")
    show = commands.add_parser("show", help="switch the picture")
    show.add_argument("what", choices=control.SHOWS)
    say = commands.add_parser("say", help="lay a card over the face or the photos for some seconds")
    say.add_argument("text")
    say.add_argument("--alarm", choices=control.ALARMS, help="the only cards that may cover a film, a game or a native program")
    run = commands.add_parser("run", help="give the screen to a native program until it ends")
    run.add_argument("unit")
    return parser


def _covered(current: control.Control) -> str:
    if current.run:
        return current.run
    return current.show if current.show in control.REMOTE else ""


def _status(_arguments: argparse.Namespace, config: settings.Config) -> int:
    current = control.read(config.run_dir)
    if not projector.connected(config.connector):
        on = UNPLUGGED
    elif current.run:
        on = f"run {current.run}"
    else:
        on = current.show
    sys.stdout.write(f"{on}\n")
    return 0


def _down(config: settings.Config, what: str, address: str) -> None:
    now = time.time()
    text = f"The {what} do not answer."
    control.update(config.run_dir, lambda current: control.with_card(control.to_face(current, now), text, "", now + config.card_seconds))
    raise Refusal(f"{what}: {address} does not answer within {config.reach_seconds} seconds, the face says so; check the address in the settings file and the server")


def _pictures(config: settings.Config) -> None:
    try:
        rows = photos.listing(config.photos_dir)
    except OSError as error:
        raise Refusal(f"photos: {config.photos_dir} cannot be read ({error.strerror}); create the folder or set SCREEN_PHOTOS_DIR") from error
    if not rows:
        raise Refusal(f"photos: {config.photos_dir} holds no picture; put .jpg, .png or .webp files there")


def _show(arguments: argparse.Namespace, config: settings.Config) -> int:
    what = arguments.what
    control.read(config.run_dir)
    if what in control.REMOTE:
        address = config.films_url if what == "films" else config.games_url
        if not reach.answers(address, config.reach_seconds):
            _down(config, what, address)
    if what == "photos":
        _pictures(config)
    now = time.time()
    control.update(config.run_dir, lambda current: replace(control.to_face(current, now), show=what))
    if not projector.connected(config.connector):
        sys.stderr.write(f"walle-screen: no projector is plugged in; {what} shows once one is\n")
    return 0


def _card_text(raw: str) -> str:
    text = " ".join(raw.split())
    if not text:
        raise Refusal("say: the text is empty; give the words the card shows")
    if len(text) > CARD_LIMIT or not text.isprintable():
        raise Refusal(f"say: a card holds at most {CARD_LIMIT} printable characters, this text has {len(text)}; say it shorter")
    return text


def _say(arguments: argparse.Namespace, config: settings.Config) -> int:
    text = _card_text(arguments.text)
    alarm = arguments.alarm if arguments.alarm else ""
    now = time.time()
    until = now + (config.alarm_seconds if alarm else config.card_seconds)

    def change(current: control.Control) -> control.Control:
        covered = _covered(current)
        if not alarm and covered:
            raise Refusal(f"say: {covered} is on and only --alarm smoke, water or fire may cover it; speak instead")
        if not alarm and current.alarm and now < current.card_until:
            raise Refusal(f"say: the {current.alarm} alarm is on the screen and a plain card may not replace it; speak instead")
        if not alarm and current.show == "off":
            raise Refusal("say: the screen is off; run 'walle-screen show face' first or speak instead")
        base = control.to_face(current, now) if covered or current.show == "off" else replace(current, news=now)
        return control.with_card(base, text, alarm, until)

    control.update(config.run_dir, change)
    return 0


def _run(arguments: argparse.Namespace, config: settings.Config) -> int:
    unit = arguments.unit
    if unit not in config.run_units:
        allowed = ", ".join(config.run_units) if config.run_units else "none"
        raise Refusal(f"run: {unit} may not take the screen, allowed are: {allowed}; add it to SCREEN_RUN_UNITS in the settings file")
    now = time.time()
    control.update(config.run_dir, lambda current: replace(control.to_face(current, now), run=unit))
    return 0


ACTIONS = {None: _status, "show": _show, "say": _say, "run": _run}


def main(argv: list[str], environment: Mapping[str, str]) -> int:
    """Args:
        argv: nothing to print what is on, or show <picture>, say <text> or run <unit>.
        environment: the process environment, which names the settings file.

    Returns:
        0 when the command took effect, 1 when it was refused; an unknown word ends with 2 and the choices.
    """
    arguments = _parser().parse_args(argv)
    try:
        config = settings.from_environment(environment)
        return ACTIONS[arguments.command](arguments, config)
    except (settings.ConfigError, control.ControlError, Refusal) as error:
        sys.stderr.write(f"walle-screen: {error}\n")
    except PermissionError as error:
        sys.stderr.write(f"walle-screen: {error.filename} may not be written; add your user to the group walle-screen or use sudo\n")
    return 1


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:], os.environ))
