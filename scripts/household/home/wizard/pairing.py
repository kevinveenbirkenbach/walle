from __future__ import annotations

import time
from typing import Any

from ..walle_home import policy as rulebook
from ..walle_home.rules import OPENINGS
from .book import Book
from .hub import Hub, HubError
from .terminal import Terminal

OPEN_SECONDS = 180
SWITCH_SECONDS = 3
WORDS = {
    rulebook.LAMP: "a lamp",
    rulebook.SOCKET: "a socket or a switch",
    rulebook.SENSOR: "a sensor for",
    "other": "a lock, a heater or a siren",
}
RULES = (
    (rulebook.ALONE, "alone: walle switches it when somebody tells him to"),
    (rulebook.ASK, "ask: a resident has to say yes in the chat each time"),
    (rulebook.NEVER, "never: walle does not even see it; take this for a heat lamp"),
)


def wait(terminal: Terminal, hub: Hub, listening: int) -> dict[str, Any] | None:
    """
    Args:
        terminal: shows how far the device is.
        hub: the signed-in connection.
        listening: the number under which the pairing events arrive.

    Returns:
        The device, or None when none came or it fell asleep halfway.
    """
    end = time.monotonic() + OPEN_SECONDS
    heard = False
    while (event := hub.event(listening, end - time.monotonic())) is not None:
        kind = event["type"]
        if kind == "device_joined":
            heard = True
            terminal.tell("Something answers. Wait, it introduces itself ...")
        elif kind == "device_fully_initialized":
            return event["device_info"]
    if heard:
        terminal.tell(
            "It answered, but then it fell asleep. Press its button every few seconds."
        )
    else:
        terminal.tell(
            "Nothing answered. Hold the button longer, about 5 to 10 seconds,",
            "and bring the device within 2 metres of the stick.",
        )
    return None


def _rule_of(unit: dict[str, Any], entry: rulebook.Entry) -> str:
    return rulebook.rule_for(
        unit["kind"], unit["forbidden"], unit["label"], unit["maker"], entry
    )


def _shown(unit: dict[str, Any], entry: rulebook.Entry) -> str:
    return f"{entry.name} in {entry.room}, rule {_rule_of(unit, entry)}"


class Pairing:
    def __init__(self, terminal: Terminal, hub: Hub, book: Book) -> None:
        """
        Args:
            terminal: asks the owner.
            hub: the signed-in connection.
            book: the policy file.
        """
        self._terminal = terminal
        self._hub = hub
        self._book = book

    def run(self) -> int:
        """
        Returns:
            How many devices came.
        """
        count = 0
        while self._terminal.yes("Do you want to pair a device now?"):
            self._terminal.tell("Press the button of the next device.")
            listening = self._hub.follow("zha/devices/permit", duration=OPEN_SECONDS)
            device = wait(self._terminal, self._hub, listening)
            self._hub.follow("zha/devices/permit", duration=0)
            if device is not None:
                self._came(device)
                count += 1
        return count

    def _came(self, device: dict[str, Any]) -> None:
        names = [device[part] for part in ("manufacturer", "model") if device[part]]
        self._terminal.tell(" ".join(["Here it is.", *names]))
        for unit in self._units(f"zha:{device['ieee']}"):
            self.introduce(unit)

    def _units(self, key: str) -> list[dict[str, Any]]:
        for _ in range(10):
            found = [
                unit
                for unit in self._hub.ask("walle_home/units")
                if unit["key"] == key or unit["key"].startswith(f"{key}-")
            ]
            if found:
                return found
            time.sleep(1)
        self._terminal.tell("It has nothing to switch and nothing to read.")
        return []

    def others(self) -> None:
        known = self._book.open().devices
        units = self._hub.ask("walle_home/units")
        for unit in units:
            if unit["key"] in known or unit["forbidden"]:
                continue
            if self._terminal.yes(f"There is also {unit['label']}. Shall we name it?"):
                self.introduce(unit)
        while (unit := self._to_change(units)) is not None:
            self.introduce(unit)

    def _to_change(self, units: list[dict[str, Any]]) -> dict[str, Any] | None:
        known = self._book.open().devices
        here = [unit for unit in units if unit["key"] in known]
        if not here or not self._terminal.yes(
            "Do you want to change the name or the rule of a device?"
        ):
            return None
        lines = [_shown(unit, known[unit["key"]]) for unit in here]
        return here[self._terminal.choose("Which one?", lines)]

    def introduce(self, unit: dict[str, Any]) -> None:
        """
        Args:
            unit: what the device can do.
        """
        known = self._book.open().devices.get(unit["key"])
        if known is not None:
            self._terminal.tell(f"I know it: {_shown(unit, known)}.")
            if self._terminal.yes("Keep that?"):
                return
        words = WORDS[unit["kind"]]
        what = ", ".join(sorted(unit["readings"]))
        self._terminal.tell(f"It is {words} {what}".rstrip() + ".")
        line = self._rule(unit)
        self._keep(line, self._saved(unit))
        units = self._hub.ask("walle_home/units")
        gone = self._gone(unit, units)
        while True:
            place = self._place()
            try:
                self._book.put(unit["key"], place | line, gone)
                break
            except rulebook.PolicyError as err:
                self._terminal.tell(f"That does not work: {err}. Try another name.")
        halves = [one for one in units if one["device_id"] == unit["device_id"]]
        gets_name = unit["device_id"] is not None and len(halves) <= 1
        self._hub.save("policy.yml", self._book.text)
        if unit["device_id"] is not None:
            self._show(unit, place, len(halves) > 1)
        self._report(self._renamed(unit, place["name"], gets_name), place)

    def _report(self, unit: dict[str, Any] | None, place: dict[str, str]) -> None:
        saved = f"Saved: {place['name']} in {place['room']}"
        if unit is None:
            self._terminal.tell(
                f"{saved}. Home Assistant does not show this channel any more,",
                "so I cannot say its rule. Add the device again once it is there to see it.",
            )
            return
        self._terminal.tell(f"{saved}, rule {self._real_rule(unit)}.")

    def _renamed(
        self, unit: dict[str, Any], name: str, whole: bool
    ) -> dict[str, Any] | None:
        """
        Args:
            unit: the device as it was before it got its name.
            name: what the owner calls it now.
            whole: Home Assistant calls the whole device by that name.

        Returns:
            The device as walle sees it from now on, or None when Home
            Assistant does not show it any more.
        """
        if whole:
            return unit | {"label": name}
        now = self._hub.ask("walle_home/units")
        return next((one for one in now if one["key"] == unit["key"]), None)

    def _saved(self, unit: dict[str, Any]) -> list[rulebook.Entry]:
        """
        Args:
            unit: the device that gets a name now.

        Returns:
            Its line, or as long as it has none those under its older keys.
        """
        devices = self._book.open().devices
        keys = [unit["key"]] if unit["key"] in devices else unit["aliases"]
        return [devices[key] for key in keys if key in devices]

    def _gone(self, unit: dict[str, Any], units: list[dict[str, Any]]) -> list[str]:
        """
        Args:
            unit: the device that gets a name now.
            units: every device.

        Returns:
            Its old lines that no unnamed half of the same device still needs.
        """
        known = {*self._book.open().devices, unit["key"]}
        needed = {one["key"] for one in units}
        for one in units:
            if one["key"] not in known:
                needed.update(one["aliases"])
        return [key for key in unit["aliases"] if key not in needed]

    def _real_rule(self, unit: dict[str, Any]) -> str:
        entry = self._book.open().devices[unit["key"]]
        rule = _rule_of(unit, entry)
        if rule == rulebook.NEVER != entry.rule:
            self._terminal.tell(
                "This name or room means something hot, a door, a lock or an alarm,",
                "so walle never sees it.",
                "If that is wrong, change the name of the device below, and in",
                "Home Assistant, too, when it has another name there.",
            )
        return rule

    def _place(self) -> dict[str, str]:
        rooms = sorted({entry.room for entry in self._book.open().devices.values()})
        if rooms:
            self._terminal.tell(f"Rooms so far: {', '.join(rooms)}")
        room = self._terminal.text("In which room is it?")
        return {"room": room, "name": self._terminal.text("What do you call it?")}

    def _rule(self, unit: dict[str, Any]) -> dict[str, Any]:
        if unit["forbidden"]:
            self._terminal.tell("walle never sees it. That cannot be changed.")
            return {"rule": rulebook.NEVER}
        if unit["switch"] is None:
            return self._sensor(unit)
        if rulebook.sounds(unit["kind"], unit["maker"]) is not None:
            self._terminal.tell(
                f"Its maker calls it {unit['maker']}.",
                "That means something hot, a door, a lock or an alarm,",
                "so walle never sees it. That cannot be changed.",
            )
            return {"rule": rulebook.NEVER}
        if unit["kind"] == rulebook.SOCKET:
            return self._socket(unit)
        works = self._try(unit["switch"])
        return {"rule": self._choose() if works else rulebook.ASK}

    def _sensor(self, unit: dict[str, Any]) -> dict[str, Any]:
        line: dict[str, Any] = {}
        if OPENINGS & unit["readings"].keys() and self._terminal.yes(
            "Is it on the door of a fridge or a freezer?"
        ):
            line["guard"] = "fridge"
        self._terminal.tell("What he reads can go to the company whose AI answers him.")
        readable = self._terminal.yes("May walle read it?")
        return line | {"rule": rulebook.ALONE if readable else rulebook.NEVER}

    def _socket(self, unit: dict[str, Any]) -> dict[str, Any]:
        plugged = self._terminal.maybe(
            "What is plugged in or wired to it? Press Enter if you do not know."
        )
        if not plugged:
            self._terminal.tell("Then it stays on ask, and I do not switch it now.")
            return {"rule": rulebook.ASK}
        meaning = rulebook.means(plugged)
        if meaning == rulebook.LOCK:
            self._terminal.tell(
                "Doors, gates, locks and alarms are never switched from afar."
            )
            return {"plugged_in": plugged, "rule": rulebook.NEVER}
        if meaning is None and rulebook.cools(plugged):
            self._terminal.tell(
                "Its fan has to cool it down first, so I do not switch it now.",
                "A resident has to say yes each time before walle cuts its power.",
            )
            return {"plugged_in": plugged, "hot": False, "rule": self._choose()}
        hot = meaning == rulebook.HOT or self._terminal.yes(
            "Does it get hot, like an oven, an iron or a heater?"
        )
        line = {"plugged_in": plugged, "hot": hot}
        if hot:
            self._terminal.tell("Hot things are never switched from afar.")
            return line | {"rule": rulebook.NEVER}
        may = self._terminal.yes("May I switch it for 3 seconds now?")
        if may and not self._try(unit["switch"]):
            return line | {"rule": rulebook.ASK}
        return line | {"rule": self._choose()}

    def _keep(self, line: dict[str, Any], saved: list[rulebook.Entry]) -> None:
        plugged = line["plugged_in"] if "plugged_in" in line else ""
        kept = any(one.guard == rulebook.MUST_BE_ON for one in saved)
        if (kept or rulebook.spoils(plugged)) and self._terminal.yes(
            "Must it always be on? Then I tell everybody when it is off."
        ):
            line["guard"] = rulebook.MUST_BE_ON
        self._standby(line, plugged, saved)

    def _standby(
        self, line: dict[str, Any], plugged: str, saved: list[rulebook.Entry]
    ) -> None:
        drew = [one for one in saved if one.standby is not None]
        inside = plugged.casefold()
        same = [one.standby for one in drew if one.plugged_in.casefold() == inside]
        if same:
            line["standby"] = min(same)
        elif drew:
            self._terminal.tell(
                "I drop its standby power: something else is in it now."
            )

    def _try(self, entity_id: str) -> bool:
        while True:
            self._terminal.tell("Look at it: I switch it there and back now.")
            state = self._hub.rest("GET", f"/api/states/{entity_id}", None)["state"]
            other = "off" if state == "on" else "on"
            try:
                self._hub.switch(entity_id, other)
                time.sleep(SWITCH_SECONDS)
                self._hub.switch(entity_id, "off" if other == "on" else "on")
            except HubError as err:
                self._terminal.tell(f"It did not answer: {err}")
            if self._terminal.yes(f"Did it go {other} and back?"):
                return True
            if not self._terminal.yes("Shall I try again?"):
                self._terminal.tell("Then it stays on ask.")
                return False

    def _choose(self) -> str:
        lines = [line for _, line in RULES]
        return RULES[self._terminal.choose("What may walle do with it?", lines)][0]

    def _show(self, unit: dict[str, Any], place: dict[str, str], half: bool) -> None:
        areas = self._hub.ask("config/area_registry/list")
        found = [
            area["area_id"]
            for area in areas
            if area["name"].casefold() == place["room"].casefold()
        ]
        if not found:
            fresh = self._hub.ask("config/area_registry/create", name=place["room"])
            found = [fresh["area_id"]]
        own = {} if half else {"name_by_user": place["name"]}
        self._hub.ask(
            "config/device_registry/update",
            device_id=unit["device_id"],
            area_id=found[0],
            **own,
        )
        if half and unit["switch"] is not None:
            self._hub.ask(
                "config/entity_registry/update",
                entity_id=unit["switch"],
                name=place["name"],
            )
