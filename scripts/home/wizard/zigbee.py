from __future__ import annotations

import json
import time
from datetime import UTC, datetime
from typing import Any

from .hub import ENTRIES, FLOW, Hub, HubError, entries_of, flow_begin

ZHA = "zha"
OPTIONS = "/api/config/config_entries/options/flow"
FLOW_SECONDS = 180
NEW_NETWORK = ("setup_strategy_recommended", "form_new_network", "form_initial_network")
FROM_FILE = (
    "intent_reconfigure",
    "setup_strategy_advanced",
    "migration_strategy_advanced",
    "upload_manual_backup",
    "skip_reset_old_radio",
)
FRAMES_A_DAY = 200_000
DONE = ("create_entry", "reconfigure_successful")


class _Walk:
    def __init__(self, hub: Hub, port: str, saved: str | None) -> None:
        """
        Args:
            hub: the signed-in connection.
            port: where Home Assistant finds the stick.
            saved: the saved network, or None to form a new one.
        """
        self._hub = hub
        self._port = port
        self._saved = saved
        self._wanted = NEW_NETWORK if saved is None else FROM_FILE

    def _answer(self, step: dict[str, Any]) -> dict[str, Any]:
        name = step["step_id"]
        if step["type"] == "menu":
            for option in self._wanted:
                if option in step["menu_options"]:
                    return {"next_step_id": option}
            raise HubError(f"Home Assistant offers no way on at {name}")
        if name == "choose_serial_port":
            return {"path": self._port}
        if name == "upload_manual_backup":
            return {"uploaded_backup_file": self._hub.upload("network", self._saved)}
        if name == "confirm_ezsp_ieee_overwrite":
            return {"overwrite_coordinator_ieee": True}
        if name in ("init", "verify_radio"):
            return {}
        if name == "manual_pick_radio_type":
            raise HubError("no Zigbee stick answers; is it plugged in?")
        raise HubError(f"the setup of the stick stopped at {name}")

    def run(self, path: str, step: dict[str, Any]) -> None:
        """
        Args:
            path: the kind of flow.
            step: its first step.

        Raises:
            HubError: the flow stopped before the stick was ready.
        """
        end = time.monotonic() + FLOW_SECONDS
        address = f"{path}/{step['flow_id']}"
        while time.monotonic() < end:
            if step["type"] in DONE or step.get("reason") in DONE:
                return
            if step["type"] == "abort":
                more = (step.get("description_placeholders") or {}).get("error", "")
                raise HubError(f"the stick was refused: {step['reason']} {more}")
            if step.get("errors"):
                raise HubError(f"the stick was refused: {step['errors']}")
            if step["type"] == "progress":
                time.sleep(1)
                step = self._hub.rest("GET", address, None)
                if step["type"] == "progress":
                    continue
                if step["type"] == "progress_done":
                    step = self._hub.rest("POST", address, {})
                continue
            step = self._hub.rest("POST", address, self._answer(step))
        raise HubError("the setup of the stick took too long")


def ready(hub: Hub) -> bool:
    """
    Args:
        hub: the signed-in connection.

    Returns:
        Whether the Zigbee network runs.
    """
    return any(entry["state"] == "loaded" for entry in entries_of(hub, ZHA))


def _wait(hub: Hub) -> None:
    end = time.monotonic() + FLOW_SECONDS
    while not ready(hub):
        if time.monotonic() > end:
            raise HubError("the Zigbee network does not run; is the stick plugged in?")
        time.sleep(1)


def form(hub: Hub, port: str) -> None:
    """
    Args:
        hub: the signed-in connection.
        port: where Home Assistant finds the stick.

    Raises:
        HubError: the stick does not answer or was refused.
    """
    _Walk(hub, port, None).run(FLOW, flow_begin(hub, ZHA))
    _wait(hub)


def save(hub: Hub) -> str:
    """
    Args:
        hub: the signed-in connection.

    Returns:
        The network with its key, as the file that restore needs.

    Raises:
        HubError: the network does not run or its copy is not complete.
    """
    answer = hub.ask("zha/network/backups/create")
    if not answer["is_complete"]:
        raise HubError("the stick gave back an incomplete copy of its network")
    return json.dumps(answer["backup"])


def _network(backup: dict[str, Any]) -> tuple[str, str]:
    info = backup["network_info"]
    return info["network_key"]["key"], info["extended_pan_id"]


def same(one: str, other: str) -> bool:
    """
    Args:
        one: what save returned.
        other: what save returned another time.

    Returns:
        Whether both are the same network.
    """
    return _network(json.loads(one)) == _network(json.loads(other))


def begin(hub: Hub, port: str, saved: str | None) -> None:
    """
    Args:
        hub: the signed-in connection.
        port: where Home Assistant finds the stick.
        saved: the saved network, or None for a new one.

    Raises:
        HubError: the stick does not answer or was refused.
    """
    if entries_of(hub, ZHA):
        _wait(hub)
    elif saved is None:
        form(hub, port)
    else:
        restore(hub, port, saved)


def freshest(saved: str, listed: list[dict[str, Any]], now: datetime) -> str:
    """
    Args:
        saved: what save returned some time ago.
        listed: the copies that Home Assistant made by itself.
        now: the time.

    Returns:
        The newest copy of the saved network. Its frame counter is ahead of
        everything the old stick can have sent, or the devices would ignore it.
    """
    first = json.loads(saved)
    ours = [backup for backup in listed if _network(backup) == _network(first)]
    best = max(
        [first, *ours], key=lambda one: datetime.fromisoformat(one["backup_time"])
    )
    age = now - datetime.fromisoformat(best["backup_time"])
    best["network_info"]["network_key"]["tx_counter"] += FRAMES_A_DAY * (
        max(age.days, 0) + 1
    )
    return json.dumps(best)


def _settled_in(hub: Hub) -> bool:
    try:
        return all(step["done"] for step in hub.rest("GET", "/api/onboarding", None))
    except HubError:
        return True


def _listed(hub: Hub) -> list[dict[str, Any]]:
    try:
        return hub.ask("zha/network/backups/list")
    except HubError:
        return []


def restore(hub: Hub, port: str, saved: str) -> None:
    """
    Args:
        hub: the signed-in connection.
        port: where Home Assistant finds the new stick.
        saved: what save returned.

    Raises:
        HubError: the stick does not answer or did not take the network.
    """
    before = entries_of(hub, ZHA)
    walk = _Walk(hub, port, freshest(saved, _listed(hub), datetime.now(UTC)))
    if before:
        entry = before[0]["entry_id"]
        # Exception: a dead stick that Home Assistant still counts as alive breaks the options flow; the reload makes it notice.
        hub.rest("POST", f"{ENTRIES}/{entry}/reload", None)
        walk.run(OPTIONS, hub.rest("POST", OPTIONS, {"handler": entry}))
    elif not _settled_in(hub):
        # Exception: before its first setup is finished, Home Assistant forms a new network and never asks for the saved one.
        raise HubError("finish the first setup of Home Assistant in the browser first")
    else:
        walk.run(FLOW, flow_begin(hub, ZHA))
    _wait(hub)
    if not same(save(hub), saved):
        raise HubError("the stick runs another network than the saved one")
