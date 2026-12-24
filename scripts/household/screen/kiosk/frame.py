from __future__ import annotations

from collections.abc import Callable

from scripts.household.screen import control as controls
from scripts.household.screen.config import Config

LEAVING = ("idle", "listening", "muted")


def pictures(control: controls.Control, state: dict[str, str]) -> bool:
    """Args:
        control: what is on.
        state: the shared state of walle.

    Returns:
        True when the photos may be seen now: they are on, and in guest mode only when they were asked for during this very visit.
    """
    if control.show != "photos":
        return False
    return state["state"] != "guest" or (control.guests != "" and control.guests == state["since"])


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
        self.visit: str | None = None
        self.fresh = True

    def _guests(self, state: dict[str, str]) -> dict[str, str]:
        told = bool(state["since"] or state["by"])
        if state["state"] == "guest":
            self.visit = state["since"]
        elif told and state["state"] in LEAVING:
            self.visit = None
        elif told and self.fresh:
            self.visit = ""
        self.fresh = self.fresh and not told and state["state"] != "guest"
        return state if self.visit is None else {**state, "state": "guest", "since": self.visit}

    def frame(self, control: controls.Control, state: dict[str, str]) -> dict[str, object]:
        """Args:
            control: what is on.
            state: the shared state of walle.

        Returns:
            What the page draws now: the picture, the state, the card with its alarm, and blank once the face had no news for the idle time. Photos that guests may not see give way to the face, and so does the black picture of off while an alarm is shown. A guest visit that was seen lasts until a state with a writer or a start says idle, listening or muted; another state or an unreadable file does not end it. A kiosk whose first told state is none of these takes guests for there.
        """
        now = self.clock()
        mark = (state["state"], state["since"], control.show, control.news)
        if mark != self.seen:
            self.seen = mark
            self.changed = now
        card = control.card if now < control.card_until else ""
        ruled = self._guests(state)
        hidden = control.show == "photos" and not pictures(control, ruled)
        warned = control.show == "off" and controls.live(control, now) != ""
        show = "face" if hidden or warned else control.show
        return {
            "show": show,
            "state": state["state"],
            "card": card,
            "alarm": control.alarm if card else "",
            "blank": show == "face" and not card and now - self.changed >= self.config.idle_seconds,
            "photo_seconds": self.config.photo_seconds,
        }
