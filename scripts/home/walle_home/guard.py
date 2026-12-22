from __future__ import annotations

import logging
import time
from datetime import timedelta
from typing import TYPE_CHECKING, Any

from homeassistant.components import persistent_notification
from homeassistant.const import EVENT_STATE_CHANGED, STATE_ON
from homeassistant.core import CALLBACK_TYPE, Event, EventStateChangedData, callback
from homeassistant.helpers import entity_registry
from homeassistant.helpers.event import async_track_time_interval
from homeassistant.helpers.storage import Store
from homeassistant.util import dt as clock

from . import DOMAIN, rules
from . import things as devices
from .policy import SENSOR

if TYPE_CHECKING:
    from .home import Home

AGAIN = timedelta(seconds=45)
CHECK = timedelta(minutes=1)
RING_SECONDS = 60
CHIRP_SECONDS = 1
PEACE_SECONDS = 10 * 60
LOST_SECONDS = 10 * 60
GRACE_SECONDS = 5 * 60
SAVE_SECONDS = 60 * 60
WORDS = {
    "smoke": "SMOKE",
    "gas": "GAS",
    "carbon_monoxide": "CARBON MONOXIDE",
    "moisture": "WATER",
}
HIDDEN = "A device that walle must not see needs care. Look into Home Assistant."
_LOGGER = logging.getLogger(__name__)


class Guard:
    def __init__(self, home: Home) -> None:
        """
        Args:
            home: gives the names, the chat and Home Assistant.
        """
        self._home = home
        self._hass = home.hass
        self._store: Store[dict[str, Any]] = Store(self._hass, 1, f"{DOMAIN}.guard")
        self._watch = rules.Watch()
        self._heard: dict[str, float] = {}
        self._active: dict[str, str] = {}
        self._peace: dict[str, float] = {}
        self._lost: dict[str, float] = {}
        self._judged: dict[str, float] = {}
        self._started = self._saved = time.time()
        self._undo: list[CALLBACK_TYPE] = []

    async def start(self) -> None:
        self._undo = [
            self._hass.bus.async_listen(EVENT_STATE_CHANGED, self._changed),
            async_track_time_interval(self._hass, self._again, AGAIN),
            async_track_time_interval(self._hass, self._check, CHECK),
        ]
        if (saved := await self._store.async_load()) is not None:
            self._heard = saved["heard"]
            self._judged = saved["judged"]
            self._watch.told = {(kind, key): told for kind, key, told in saved["told"]}
        for state in self._hass.states.async_all("binary_sensor"):
            self._look(state.entity_id)

    def stop(self) -> None:
        for undo in self._undo:
            undo()

    @callback
    def _changed(self, event: Event[EventStateChangedData]) -> None:
        entity_id = event.data["entity_id"]
        if entity_id.startswith("binary_sensor."):
            self._look(entity_id)
        elif entity_id.startswith("siren."):
            self._came_back(event)
            self._silenced(event)

    @callback
    def _look(self, entity_id: str) -> None:
        state = self._hass.states.get(entity_id)
        if state is None:
            self._over(entity_id, "the alarm is over")
            return
        kind = self._danger(entity_id, state.attributes.get("device_class"))
        if kind is None:
            return
        if state.state not in devices.GONE:
            self._lost.pop(entity_id, None)
        elif entity_id in self._active:
            self._lost.setdefault(entity_id, time.time())
        if state.state == "off":
            self._judged.pop(entity_id, None)
        elif entity_id in self._judged:
            return
        if state.state == STATE_ON and entity_id not in self._active:
            self._active[entity_id] = kind
            self._peace.clear()
            self._ring()
            self._tell(
                f"{WORDS[kind]}: {self._home.label(entity_id)}! "
                "Write quiet to stop the noise for 10 minutes. "
                "Write over when somebody looked and all is well."
            )
        elif state.state == "off":
            self._over(entity_id, "the alarm is over")

    def _over(self, entity_id: str, why: str) -> None:
        if self._active.pop(entity_id, None) is None:
            return
        self._peace.pop(entity_id, None)
        self._lost.pop(entity_id, None)
        self._tell(f"{self._home.label(entity_id)}: {why}.")
        if not self._active:
            self._command("turn_off", {})

    def _danger(self, entity_id: str, shown: str | None) -> str | None:
        entry = entity_registry.async_get(self._hass).async_get(entity_id)
        known = entry and (entry.device_class or entry.original_device_class)
        return next((kind for kind in (known, shown) if kind in rules.DANGERS), None)

    @callback
    def _came_back(self, event: Event[EventStateChangedData]) -> None:
        old, new = event.data["old_state"], event.data["new_state"]
        away = old is None or old.state in devices.GONE
        if away and new is not None and new.state not in devices.GONE:
            self._ring_if_needed()

    @callback
    def _silenced(self, event: Event[EventStateChangedData]) -> None:
        new = event.data["new_state"]
        if new is None or new.state != "off" or event.context.user_id is None:
            return
        self.hush()

    def hush(self) -> bool:
        """
        Returns:
            Whether an alarm was running; it is quiet for some minutes now.
        """
        if self._active:
            until = time.time() + PEACE_SECONDS
            self._peace = dict.fromkeys(self._active, until)
            self._command("turn_off", {})
            self._tell("Somebody silenced the alarm. It rings again in 10 minutes.")
        return bool(self._active)

    def judge(self) -> bool:
        """
        Returns:
            Whether an alarm was running; its sensor is ignored until it is calm.
        """
        now, running = time.time(), list(self._active)
        for entity_id in running:
            self._judged[entity_id] = now
            self._over(entity_id, "a resident ended the alarm")
        if running:
            self._hass.async_create_task(self._save())
        return bool(running)

    @callback
    def _again(self, _now: object) -> None:
        now = time.time()
        for entity in [e for e, at in self._lost.items() if now - at >= LOST_SECONDS]:
            self._over(entity, "it broke off during its alarm, so look there yourself")
        self._ring_if_needed()

    def _ring_if_needed(self) -> None:
        now = time.time()
        if any(now >= self._peace.get(entity, 0.0) for entity in self._active):
            self._ring()

    def _ring(self) -> None:
        self._command("turn_on", {"duration": RING_SECONDS})

    def _sirens(self) -> list[str]:
        return [
            state.entity_id
            for state in self._hass.states.async_all("siren")
            if state.state not in devices.GONE
        ]

    def _command(self, action: str, values: dict[str, Any]) -> None:
        for siren in self._hass.states.async_entity_ids("siren"):
            self._hass.async_create_task(
                self._one(siren, action, values), eager_start=True
            )

    async def _one(self, siren: str, action: str, values: dict[str, Any]) -> None:
        try:
            await self._hass.services.async_call(
                "siren", action, {"entity_id": siren, **values}, blocking=True
            )
        except Exception as err:
            _LOGGER.exception(
                "%s did not follow %s: %s", siren, action, type(err).__name__
            )

    def _chirp(self) -> None:
        if self._active:
            return
        self._command("turn_on", {"duration": CHIRP_SECONDS, "volume_level": 0.0})
        self._hass.loop.call_later(CHIRP_SECONDS, self._end_chirp)

    def _end_chirp(self) -> None:
        if not self._active:
            self._command("turn_off", {})

    def _tell(self, text: str) -> None:
        self._note(text)
        self._home.write(text)

    def _note(self, text: str) -> None:
        persistent_notification.async_create(self._hass, text, "walle home")

    async def _check(self, _now: object) -> None:
        now = time.time()
        facts = self._facts(now)
        quiet = rules.quiet_now(f"{clock.now():%H:%M}", self._home.quiet)
        due, noise = self._watch.due(facts, now, quiet)
        if noise:
            self._chirp()
        for fact in due:
            self._note(fact.text)
            self._home.write(HIDDEN if fact.private else fact.text)
        if due or now - self._saved >= SAVE_SECONDS:
            await self._save()

    async def _save(self) -> None:
        self._saved = time.time()
        await self._store.async_save(
            {
                "heard": self._heard,
                "judged": self._judged,
                "told": [[*key, told] for key, told in self._watch.told.items()],
            }
        )

    def _facts(self, now: float) -> list[rules.Fact]:
        facts: list[rules.Fact] = []
        watching, hidden = 0, self._home.hidden()
        for unit in devices.units(self._hass):
            danger = bool(rules.dangers(unit.readings))
            watching += danger
            entry = self._home.entry(unit.key)
            if entry is None and not danger:
                continue
            begun = self._power(unit, now)
            if unit.kind == SENSOR:
                begun |= self._silence(unit, danger, now)
            if entry is not None and entry.guard == rules.FRIDGE:
                begun |= self._open(unit)
            label, private = self._home.name(unit), unit.key in hidden
            facts += [
                rules.Fact(kind, unit.key, label, since, private)
                for kind, since in begun.items()
            ]
        if watching and not self._sirens():
            facts.append(self._mute(watching, now))
        for entity_id, since in self._judged.items():
            label = self._home.label(entity_id)
            facts.append(rules.Fact(rules.JUDGED, entity_id, label, since, False))
        return facts

    def _mute(self, watching: int, now: float) -> rules.Fact:
        since = max(
            (
                state.last_changed.timestamp()
                for state in self._hass.states.async_all("siren")
            ),
            default=self._started,
        )
        label = f"a warning sensor ({watching} in all)"
        return rules.Fact(rules.NO_SIREN, "siren", label, min(since, now), False)

    def _power(self, unit: devices.Unit, now: float) -> dict[str, float]:
        if unit.battery is None:
            return {}
        state = self._hass.states.get(unit.battery)
        binary = unit.battery.startswith("binary_sensor.")
        if state is None or not rules.battery_low(state.state, binary):
            return {}
        return {rules.BATTERY: now}

    def _silence(
        self, unit: devices.Unit, danger: bool, now: float
    ) -> dict[str, float]:
        heard = devices.last_heard(self._hass, unit)
        saved = self._heard.get(unit.key)
        starting = now - self._started < GRACE_SECONDS
        if saved is None or (heard is not None and not starting):
            self._heard[unit.key] = max(heard or self._started, saved or 0.0)
        begun = {rules.SILENT: self._heard[unit.key]}
        if danger:
            lost = [
                state.last_changed.timestamp()
                for kind in rules.dangers(unit.readings)
                if (state := self._hass.states.get(unit.readings[kind])) is not None
                and state.state in devices.GONE
            ]
            if lost:
                begun[rules.DEAF] = min(lost)
        return begun

    def _open(self, unit: devices.Unit) -> dict[str, float]:
        since = [
            state.last_changed.timestamp()
            for kind, entity in unit.readings.items()
            if kind in rules.OPENINGS
            and (state := self._hass.states.get(entity)) is not None
            and state.state == STATE_ON
        ]
        return {rules.FRIDGE: min(since)} if since else {}
