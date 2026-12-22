from __future__ import annotations

import base64
import json
import queue
import subprocess
import threading
import time
from collections import deque
from pathlib import Path
from types import TracebackType
from typing import Any, Self

BRIDGE = Path(__file__).parent.parent / "remote" / "bridge.py"
ANSWER_SECONDS = 120
FLOW = "/api/config/config_entries/flow"
ENTRIES = "/api/config/config_entries/entry"
OURS = "walle_home"
SERVER = "mcp_server"
WANTED = {"llm_hass_api": [OURS]}
START_SECONDS = 60


class HubError(RuntimeError):
    pass


class Hub:
    def __init__(self, command: list[str]) -> None:
        """
        Args:
            command: runs python3 inside the container of Home Assistant.
        """
        code = base64.b64encode(BRIDGE.read_bytes()).decode()
        run = f"import base64;exec(base64.b64decode('{code}'))"
        self._process = subprocess.Popen(
            [*command, "-u", "-c", run],
            stdin=subprocess.PIPE,
            stdout=subprocess.PIPE,
            text=True,
        )
        self._lines: queue.Queue[dict[str, Any] | None] = queue.Queue()
        self._events: deque[tuple[int, dict[str, Any]]] = deque()
        self._number = 0
        threading.Thread(target=self._read, daemon=True).start()
        self._wait(0, ANSWER_SECONDS)

    def __enter__(self) -> Self:
        return self

    def __exit__(
        self,
        kind: type[BaseException] | None,
        error: BaseException | None,
        trace: TracebackType | None,
    ) -> None:
        self.close()

    def close(self) -> None:
        self._process.stdin.close()
        try:
            self._process.wait(timeout=15)
        except subprocess.TimeoutExpired:
            self._process.kill()
            self._process.wait()
        self._process.stdout.close()

    def _read(self) -> None:
        try:
            for line in self._process.stdout:
                self._lines.put(json.loads(line))
        except ValueError:
            pass
        self._lines.put(None)

    def _next(self, seconds: float) -> dict[str, Any] | None:
        try:
            line = self._lines.get(timeout=max(seconds, 0))
        except queue.Empty:
            return None
        if line is None:
            self._lines.put(None)
            raise HubError("the connection to Home Assistant ended")
        return line

    def _wait(self, number: int, seconds: float) -> Any:
        end = time.monotonic() + seconds
        while (line := self._next(end - time.monotonic())) is not None:
            if "event" in line:
                self._events.append((line["id"], line["event"]))
            elif line["id"] != number:
                continue
            elif "error" in line:
                raise HubError(line["error"])
            else:
                return line["answer"]
        raise HubError("Home Assistant did not answer in time")

    def _send(self, call: str, **values: object) -> int:
        self._number += 1
        question = {"id": self._number, "call": call, **values}
        self._process.stdin.write(json.dumps(question) + "\n")
        self._process.stdin.flush()
        return self._number

    def login(self, username: str, password: str) -> None:
        """
        Args:
            username: the owner's name in Home Assistant.
            password: the password; it is used once and not kept.

        Raises:
            HubError: Home Assistant refused them.
        """
        number = self._send("login", username=username, password=password)
        self._wait(number, ANSWER_SECONDS)

    def rest(self, method: str, path: str, body: object) -> Any:
        """
        Args:
            method: GET, POST or DELETE.
            path: the path on Home Assistant.
            body: the JSON body, or None.

        Returns:
            The answer.

        Raises:
            HubError: Home Assistant refused or did not answer.
        """
        number = self._send("rest", method=method, path=path, body=body)
        return self._wait(number, ANSWER_SECONDS)

    def ask(self, kind: str, **values: object) -> Any:
        """
        Args:
            kind: the type of the websocket command.
            values: its other fields.

        Returns:
            The answer.

        Raises:
            HubError: Home Assistant refused or did not answer.
        """
        number = self._send("ws", message={"type": kind, **values})
        return self._wait(number, ANSWER_SECONDS)

    def follow(self, kind: str, **values: object) -> int:
        """
        Args:
            kind: the type of a websocket command that sends events.
            values: its other fields.

        Returns:
            The number under which its events arrive.
        """
        number = self._send("ws", message={"type": kind, **values})
        self._wait(number, ANSWER_SECONDS)
        return number

    def event(self, number: int, seconds: float) -> dict[str, Any] | None:
        """
        Args:
            number: what follow returned.
            seconds: how long to wait.

        Returns:
            The next event, or None when the time is over.
        """
        end = time.monotonic() + seconds
        while True:
            while self._events:
                owner, event = self._events.popleft()
                if owner == number:
                    return event
            line = self._next(end - time.monotonic())
            if line is None:
                return None
            if "event" in line:
                self._events.append((line["id"], line["event"]))

    def switch(self, entity_id: str, action: str) -> None:
        """
        Args:
            entity_id: a lamp, socket or siren.
            action: on or off.
        """
        self.ask(
            "call_service",
            domain=entity_id.partition(".")[0],
            service=f"turn_{action}",
            target={"entity_id": entity_id},
        )

    def save(self, name: str, text: str) -> None:
        """
        Args:
            name: policy.yml or secrets.yml.
            text: its new content.
        """
        self._wait(self._send("save", name=name, text=text), ANSWER_SECONDS)

    def upload(self, name: str, text: str) -> str:
        """
        Args:
            name: the name of a file for a setup flow.
            text: its content.

        Returns:
            The id the flow expects.
        """
        return self._wait(self._send("upload", name=name, text=text), ANSWER_SECONDS)

    def integrations(self) -> list[dict[str, Any]]:
        """
        Returns:
            What Home Assistant can recognise in the home network.
        """
        return self._wait(self._send("integrations"), ANSWER_SECONDS)


def flow_step(hub: Hub, flow: dict[str, Any], values: dict[str, Any]) -> dict[str, Any]:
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


def flow_begin(hub: Hub, handler: str) -> dict[str, Any]:
    """
    Args:
        hub: the signed-in connection.
        handler: the integration to set up.

    Returns:
        The first step of its flow.
    """
    return hub.rest("POST", FLOW, {"handler": handler, "show_advanced_options": False})


def entries_of(hub: Hub, domain: str) -> list[dict[str, Any]]:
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
    while (state := entries_of(hub, OURS)[0]["state"]) != "loaded":
        if time.monotonic() > end or state == "setup_error":
            raise HubError(f"walle's part of Home Assistant does not run: {state}")
        time.sleep(1)


def ensure_tools(hub: Hub) -> list[str]:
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
    if not entries_of(hub, OURS):
        if flow_begin(hub, OURS)["type"] != "create_entry":
            raise HubError("walle's part of Home Assistant could not be set up")
        fresh.append(OURS)
    _running(hub)
    servers = entries_of(hub, SERVER)
    if servers and [entry["title"] for entry in servers] == ["walle home"]:
        return fresh
    if servers:
        raise HubError(
            f"Home Assistant already has an MCP server, {servers[0]['title']}, and it "
            "can have only one. Delete it in Home Assistant under Settings, Devices "
            "and services, Model Context Protocol Server, then start this again"
        )
    flow_step(hub, flow_begin(hub, SERVER), WANTED)
    return [*fresh, SERVER]
