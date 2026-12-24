from __future__ import annotations

import http.client
import json
import os
import subprocess
import sys
import time
import urllib.error
import urllib.request
from collections.abc import Callable
from datetime import UTC, datetime, timedelta

from tvgames import settings

PORT = 11434
QUICK = 10
LOAD_SECONDS = 300
LOOK_EVERY = 10
FOREVER = timedelta(days=365)
KEEP = -1
NO_CONTAINER = "none"
MENU = "walle-tv-games.service"


class ModelError(Exception):
    pass


def address(container: str) -> str:
    """Args:
        container: the Docker container of the local AI.

    Returns:
        The web address of its interface.

    Raises:
        ModelError: Docker does not know the container or it has no address.
    """
    question = "{{range .NetworkSettings.Networks}}{{.IPAddress}} {{end}}"
    try:
        answer = subprocess.run(["docker", "inspect", "--format", question, container], capture_output=True, text=True, timeout=QUICK, check=True)
    except (OSError, subprocess.SubprocessError) as error:
        raise ModelError(f"docker gives no answer for the container {container}; check GAMES_OLLAMA_CONTAINER in {settings.FILE}") from error
    found = answer.stdout.split()
    if not found:
        raise ModelError(f"the container {container} has no address; is it running?")
    return f"http://{found[0]}:{PORT}"


def _ask(url: str, body: dict | None, timeout: int) -> dict:
    data = None if body is None else json.dumps(body).encode()
    request = urllib.request.Request(url, data=data, headers={"Content-Type": "application/json"})
    try:
        with urllib.request.urlopen(request, timeout=timeout) as answer:
            return json.loads(answer.read())
    except (OSError, ValueError, http.client.HTTPException) as error:
        raise ModelError(f"{url}: {error}") from error


def loaded(base: str, now: datetime) -> dict[str, bool]:
    """Args:
        base: the web address of the local AI.
        now: the current time with its time zone.

    Returns:
        The models in memory; True for one that is meant to stay there for good.

    Raises:
        ModelError: no answer, or one in another form.
    """
    answer = _ask(f"{base}/api/ps", None, QUICK)
    try:
        return {row["name"]: datetime.fromisoformat(row["expires_at"]) - now > FOREVER for row in answer["models"]}
    except (KeyError, TypeError, ValueError) as error:
        raise ModelError(f"{base}/api/ps: the answer is no list of models") from error


def unload(base: str, name: str) -> None:
    """Args:
        base: the web address of the local AI.
        name: the model that leaves the memory once its current answer is done.
    """
    _ask(f"{base}/api/generate", {"model": name, "keep_alive": 0, "stream": False}, QUICK)


def load(base: str, name: str, stays: bool) -> None:
    """Args:
        base: the web address of the local AI.
        name: the model that comes back into the memory.
        stays: whether it stays there for good.
    """
    extra = {"keep_alive": KEEP} if stays else {}
    try:
        _ask(f"{base}/api/generate", {"model": name, "stream": False, **extra}, LOAD_SECONDS)
    except ModelError:
        _ask(f"{base}/api/embed", {"model": name, "input": "", **extra}, LOAD_SECONDS)


def menu_on(unit: str) -> bool:
    """Args:
        unit: the systemd unit of the menu.

    Returns:
        True until the unit has ended for good, also while it still saves.

    Raises:
        ModelError: systemd gives no answer.
    """
    try:
        answer = subprocess.run(["systemctl", "show", "--property=ActiveState", "--value", unit], capture_output=True, text=True, timeout=QUICK, check=True)
    except (OSError, subprocess.SubprocessError) as error:
        raise ModelError(f"systemd gives no answer for {unit}: {error}") from error
    return answer.stdout.strip() not in ("inactive", "failed")


def _clear(base: str, away: dict[str, bool], say: Callable[[str], object]) -> None:
    try:
        for name, stays in loaded(base, datetime.now(UTC)).items():
            unload(base, name)
            if name not in away:
                say(f"unloaded {name}")
            away[name] = away.get(name, False) or stays
    except ModelError as error:
        say(f"not unloaded: {error}")


def _bring_back(base: str, name: str, stays: bool, say: Callable[[str], object]) -> None:
    try:
        load(base, name, stays)
        say(f"loaded {name} again")
    except ModelError as error:
        say(f"{name} did not come back, it loads with the next question: {error}")


def _on(playing: Callable[[], bool], say: Callable[[str], object]) -> bool:
    try:
        return playing()
    except ModelError as error:
        say(f"the menu counts as on: {error}")
        return True


def watch(base: str, playing: Callable[[], bool], rest: Callable[[float], object], say: Callable[[str], object]) -> None:
    """Args:
        base: the web address of the local AI.
        playing: whether the menu is on; while it cannot tell, the menu counts as on.
        rest: waits for a number of seconds.
        say: takes one line for the log.
    """
    away: dict[str, bool] = {}
    while True:
        if _on(playing, say):
            _clear(base, away, say)
            rest(LOOK_EVERY)
        elif away:
            name = next(iter(away))
            _bring_back(base, name, away.pop(name), say)
        else:
            return


def main() -> int:
    """Returns:
        0 when every model had its turn, 1 when the settings or the container are wrong.
    """
    try:
        container = settings.text(os.environ, "GAMES_OLLAMA_CONTAINER")
        if container == NO_CONTAINER:
            sys.stdout.write("no local AI to unload\n")
            return 0
        watch(address(container), lambda: menu_on(MENU), time.sleep, lambda line: print(line, flush=True))
    except (settings.SettingsError, ModelError) as error:
        sys.stderr.write(f"FAIL: {error}\n")
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main())
