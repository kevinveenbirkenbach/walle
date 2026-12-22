from __future__ import annotations

from collections.abc import Callable

from scripts.screen import control as controls
from scripts.screen.config import Config


class Framer:
    def __init__(self, config: Config, clock: Callable[[], float]) -> None:
        """Args:
            config: the settings of the screen.
            clock: answers the time in seconds.
        """
        self.config = config
        self.clock = clock
        self.seen: tuple[object, ...] = ()
        self.changed = clock()

    def frame(self, control: controls.Control, state: dict[str, str]) -> dict[str, object]:
        """Args:
            control: what is on.
            state: the shared state of walle.

        Returns:
            What the page draws now: the picture, the state, the card with its alarm, and blank once the face had no news for the idle time.
        """
        now = self.clock()
        mark = (state["state"], state["since"], control.show, control.news)
        if mark != self.seen:
            self.seen = mark
            self.changed = now
        card = control.card if now < control.card_until else ""
        return {
            "show": control.show,
            "state": state["state"],
            "card": card,
            "alarm": control.alarm if card else "",
            "blank": control.show == "face" and not card and now - self.changed >= self.config.idle_seconds,
            "photo_seconds": self.config.photo_seconds,
        }
