from __future__ import annotations

import argparse
import os
import sys
import time
from collections.abc import Callable, Mapping
from dataclasses import replace

from scripts.household.screen import config as settings
from scripts.household.screen import control, projector, reach
from scripts.household.screen import state as states
from scripts.household.screen.kiosk import photos, server, session

UNPLUGGED = "unplugged"
STDIN = "-"
PAGE_SECONDS = 2
PRESS_POLL = 0.1
KEYS = {"films": "SCREEN_FILMS_URL", "games": "SCREEN_GAMES_URL"}
SLOW = ("films", "games", "photos")


class Refusal(Exception):
    pass


def _parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(prog="walle-screen", description="Switch what the projector shows. Without a command it prints what is on.")
    commands = parser.add_subparsers(dest="command")
    show = commands.add_parser("show", help="switch the picture")
    show.add_argument("what", choices=control.SHOWS)
    say = commands.add_parser("say", help="lay a card over the face or the photos for some seconds")
    say.add_argument("text", help="the words, or - to read them from standard input")
    say.add_argument("--alarm", choices=control.ALARMS, help="the only cards that may cover a film, a game or a native program")
    run = commands.add_parser("run", help="give the screen to a native program until it ends")
    run.add_argument("unit")
    press = commands.add_parser("press", help="press a few keys on the film page or the games page, for its sign-in")
    press.add_argument("keys", nargs="+", choices=control.KEYS)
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


def _calm(current: control.Control, now: float, word: str) -> None:
    alarm = control.live(current, now)
    if alarm:
        raise Refusal(f"{word}: the {alarm} alarm is on the screen; run 'walle-screen show face' when the danger is over")


def _store(config: settings.Config, began: float, change: Callable[[control.Control], control.Control]) -> None:
    def stamped(current: control.Control) -> control.Control:
        wanted = change(current)
        if wanted == current:
            return current
        return replace(wanted, asked=current.asked if control.overtaken(current, began, time.time()) else began)

    control.update(config.run_dir, stamped)


def _down(config: settings.Config, what: str, began: float) -> None:
    now = time.time()
    text = f"The {what} do not answer."

    def change(current: control.Control) -> control.Control:
        if control.overtaken(current, began, time.time()) or control.live(current, now) or _covered(current):
            return current
        return control.with_card(control.to_face(current, now), text, "", now + config.card_seconds)

    _store(config, began, change)
    raise Refusal(f"{what}: the address in {KEYS[what]} does not answer within {config.reach_seconds} seconds, or shows a certificate this box does not trust; check it in the settings file, and the server")


def _remote(config: settings.Config, what: str, began: float) -> None:
    address = config.films_url if what == "films" else config.games_url
    heard, host = reach.visit(address, config.reach_seconds, lambda name: session.finds(config, address, name))
    if host:
        raise Refusal(f"{what}: the address in {KEYS[what]} sends the browser on to {host}, which it may not find; add {host} to SCREEN_HOSTS in the settings file")
    if not heard:
        _down(config, what, began)


def _visit(config: settings.Config) -> str:
    state = states.read(config.state_file)
    if state["state"] != "guest":
        return ""
    since = state["since"]
    if not since or len(since) > control.VISIT_LIMIT or not since.isprintable():
        raise Refusal(f"photos: guest mode is on and {config.state_file} names no usable start of it, so the photos cannot be released for this visit alone; they stay away until guest mode ends")
    return since


def _pictures(config: settings.Config) -> str:
    try:
        rows = photos.listing(config.photos_dir)
    except OSError as error:
        raise Refusal(f"photos: {config.photos_dir} cannot be read ({error.strerror}); create the folder or set SCREEN_PHOTOS_DIR") from error
    if not rows:
        raise Refusal(f"photos: {config.photos_dir} holds no picture; put .jpg, .png or .webp files there")
    if reach.count(f"http://{server.HOST}:{config.port}/pictures", PAGE_SECONDS) == 0:
        raise Refusal(f"photos: the user walle-screen can read no picture in {config.photos_dir}; make the folder and its pictures readable for that user")
    return _visit(config)


def _show(arguments: argparse.Namespace, config: settings.Config) -> int:
    what = arguments.what
    if what != "face":
        _calm(control.read(config.run_dir), time.time(), "show")
    if what in control.REMOTE:
        _remote(config, what, arguments.began)
    visit = _pictures(config) if what == "photos" else ""
    now = time.time()

    def change(current: control.Control) -> control.Control:
        if what in SLOW and control.overtaken(current, arguments.began, time.time()):
            raise Refusal(f"show: another command changed the screen while the {what} were looked for, so it stays as it is; run the command again when you still want the {what}")
        if what != "face":
            _calm(current, now, "show")
        return replace(control.to_face(current, now), show=what, guests=visit)

    _store(config, arguments.began, change)
    if not projector.connected(config.connector):
        sys.stderr.write(f"walle-screen: no projector is plugged in; {what} shows once one is\n")
    return 0


def _card_text(raw: str) -> str:
    text = " ".join(raw.split())
    if not text:
        raise Refusal("say: the text is empty; give the words the card shows")
    if len(text) > control.CARD_LIMIT or not text.isprintable():
        raise Refusal(f"say: a card holds at most {control.CARD_LIMIT} printable characters, this text has {len(text)}; say it shorter")
    return text


def _say(arguments: argparse.Namespace, config: settings.Config) -> int:
    text = _card_text(sys.stdin.read() if arguments.text == STDIN else arguments.text)
    alarm = arguments.alarm if arguments.alarm else ""
    now = time.time()
    until = now + (config.alarm_seconds if alarm else config.card_seconds)

    def change(current: control.Control) -> control.Control:
        covered = _covered(current)
        if not alarm and covered:
            raise Refusal(f"say: {covered} is on and only --alarm smoke, water or fire may cover it; speak instead")
        if not alarm and control.live(current, now):
            raise Refusal(f"say: the {current.alarm} alarm is on the screen and a plain card may not replace it; speak instead")
        if not alarm and current.show == "off":
            raise Refusal("say: the screen is off, so no card shows; wait until it is on again or tell the person another way")
        base = control.to_face(current, now) if covered else replace(current, news=now)
        return control.with_card(base, text, alarm, until)

    _store(config, arguments.began, change)
    return 0


def _run(arguments: argparse.Namespace, config: settings.Config) -> int:
    unit = arguments.unit
    if unit not in config.run_units:
        allowed = ", ".join(config.run_units) if config.run_units else "none"
        raise Refusal(f"run: {unit} may not take the screen, allowed are: {allowed}; add it to SCREEN_RUN_UNITS in the settings file")
    if not projector.connected(config.connector):
        raise Refusal("run: no projector is plugged in, so no program can take the screen; plug it in and run the command again")
    now = time.time()

    def change(current: control.Control) -> control.Control:
        _calm(current, now, "run")
        return replace(control.to_face(current, now), run=unit)

    _store(config, arguments.began, change)
    return 0


def _waiting(current: control.Control) -> bool:
    return bool(current.keys) and time.time() - current.keys_at <= session.KEY_SECONDS


def _press(arguments: argparse.Namespace, config: settings.Config) -> int:
    keys = arguments.keys
    if len(keys) > control.KEY_LIMIT:
        raise Refusal(f"press: one command takes at most {control.KEY_LIMIT} keys, these are {len(keys)}; send them in parts")
    if not projector.connected(config.connector):
        raise Refusal("press: no projector is plugged in, so no page is open; plug it in and show the films first")
    while _waiting(control.read(config.run_dir)):
        time.sleep(PRESS_POLL)
    now = time.time()

    def change(current: control.Control) -> control.Control:
        _calm(current, now, "press")
        if current.run or current.show not in control.REMOTE:
            raise Refusal("press: keys go to the film page or the games page only; run 'walle-screen show films' first")
        if _waiting(current):
            raise Refusal("press: other keys were sent at the same moment and are not pressed yet; send these again")
        return replace(current, keys=" ".join(keys), keys_at=now)

    _store(config, arguments.began, change)
    return 0


ACTIONS = {None: _status, "show": _show, "say": _say, "run": _run, "press": _press}


def main(argv: list[str], environment: Mapping[str, str]) -> int:
    """Args:
        argv: nothing to print what is on, or show <picture>, say <text>, run <unit> or press <key>...
        environment: the process environment, which names the settings file.

    Returns:
        0 when the command took effect, 1 when it was refused; an unknown word ends with 2 and the choices.
    """
    arguments = _parser().parse_args(argv)
    arguments.began = time.time()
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
