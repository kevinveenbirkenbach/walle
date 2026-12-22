from __future__ import annotations

import time
from typing import Any

from .hub import Hub, HubError

FLOW = "/api/config/config_entries/flow"
ENTRIES = "/api/config/config_entries/entry"
OURS = "walle_home"
SERVER = "mcp_server"
WANTED = {"llm_hass_api": [OURS]}
START_SECONDS = 60


def step(hub: Hub, flow: dict[str, Any], values: dict[str, Any]) -> dict[str, Any]:
    """
    Args:
        hub: the signed-in connection.
        flow: the last answer of a setup flow.
        values: the answers to its form.

    Returns:
        The next step of the flow.

    Raises:
        HubError: the flow stopped or did not accept the values.
    """
    result = hub.rest("POST", f"{FLOW}/{flow['flow_id']}", values)
    if result["type"] == "abort":
        raise HubError(f"Home Assistant stopped the setup: {result['reason']}")
    if result.get("errors"):
        raise HubError(f"Home Assistant did not accept it: {result['errors']}")
    return result


def begin(hub: Hub, handler: str) -> dict[str, Any]:
    """
    Args:
        hub: the signed-in connection.
        handler: the integration to set up.

    Returns:
        The first step of its flow.
    """
    return hub.rest("POST", FLOW, {"handler": handler, "show_advanced_options": False})


def of(hub: Hub, domain: str) -> list[dict[str, Any]]:
    """
    Args:
        hub: the signed-in connection.
        domain: an integration.

    Returns:
        Its entries in Home Assistant.
    """
    return hub.rest("GET", f"{ENTRIES}?domain={domain}", None)


def _running(hub: Hub) -> None:
    end = time.monotonic() + START_SECONDS
    while (state := of(hub, OURS)[0]["state"]) != "loaded":
        if time.monotonic() > end or state == "setup_error":
            raise HubError(f"walle's part of Home Assistant does not run: {state}")
        time.sleep(1)


def ensure(hub: Hub) -> list[str]:
    """
    Args:
        hub: the signed-in connection.

    Returns:
        What was set up now; empty when everything was there.

    Raises:
        HubError: our component is not installed or does not run, or the owner
            has a tool server of their own.
    """
    fresh = []
    if not of(hub, OURS):
        if begin(hub, OURS)["type"] != "create_entry":
            raise HubError("walle's part of Home Assistant could not be set up")
        fresh.append(OURS)
    _running(hub)
    servers = of(hub, SERVER)
    if servers and [entry["title"] for entry in servers] == ["walle home"]:
        return fresh
    if servers:
        raise HubError(
            f"Home Assistant already has an MCP server, {servers[0]['title']}, and it "
            "can have only one. Delete it in Home Assistant under Settings, Devices "
            "and services, Model Context Protocol Server, then start this again"
        )
    step(hub, begin(hub, SERVER), WANTED)
    return [*fresh, SERVER]
