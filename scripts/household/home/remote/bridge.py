import asyncio
import json
import os
import sys
import time
from pathlib import Path

import aiohttp
import homeassistant
from homeassistant.generated.zeroconf import ZEROCONF

BASE = "http://127.0.0.1:8123"
CLIENT = f"{BASE}/"
FOLDER = Path("/config/walle_home")
FILES = ("policy.yml", "secrets.yml")
INTEGRATIONS = Path(homeassistant.__file__).parent / "components"


def tell(number: int, **values: object) -> None:
    """
    Args:
        number: the number of the question this belongs to.
        values: what to write to the wizard.
    """
    print(json.dumps({"id": number, **values}), flush=True)


class Bridge:
    def __init__(self, session: aiohttp.ClientSession) -> None:
        """
        Args:
            session: for every request to Home Assistant.
        """
        self._session = session
        self._access: str | None = None
        self._refresh: str | None = None
        self._until = 0.0
        self._socket: aiohttp.ClientWebSocketResponse | None = None
        self._tasks: set[asyncio.Task[None]] = set()

    async def _trade(self, **grant: str) -> None:
        given = {"client_id": CLIENT, **grant}
        _, tokens = await self._http("POST", "/auth/token", data=given)
        self._access = tokens["access_token"]
        if "refresh_token" in tokens:
            self._refresh = tokens["refresh_token"]
        self._until = time.monotonic() + tokens["expires_in"] / 2

    async def _renewed(
        self, method: str, path: str, **body: object
    ) -> tuple[int, dict | list | str]:
        if self._refresh is not None and time.monotonic() > self._until:
            await self._trade(grant_type="refresh_token", refresh_token=self._refresh)
        return await self._http(method, path, **body)

    async def _http(
        self, method: str, path: str, **body: object
    ) -> tuple[int, dict | list | str]:
        headers = {"Authorization": f"Bearer {self._access}"} if self._access else {}
        request = self._session.request(method, BASE + path, headers=headers, **body)
        async with request as answer:
            text = await answer.text()
        try:
            return answer.status, json.loads(text)
        except ValueError:
            return answer.status, text

    async def login(self, number: int, username: str, password: str) -> None:
        start = {
            "client_id": CLIENT,
            "handler": ["homeassistant", None],
            "redirect_uri": CLIENT,
        }
        _, flow = await self._http("POST", "/auth/login_flow", json=start)
        given = {"client_id": CLIENT, "username": username, "password": password}
        path = f"/auth/login_flow/{flow['flow_id']}"
        _, result = await self._http("POST", path, json=given)
        if result.get("type") != "create_entry":
            tell(number, error="Home Assistant refused this name and password")
            return
        await self._trade(grant_type="authorization_code", code=result["result"])
        self._socket = await self._session.ws_connect(
            f"{BASE}/api/websocket", max_msg_size=0
        )
        await self._socket.receive_json()
        await self._socket.send_json({"type": "auth", "access_token": self._access})
        await self._socket.receive_json()
        self._keep(self._listen())
        tell(number, answer=None)

    def _keep(self, work: object) -> None:
        task = asyncio.ensure_future(work)
        self._tasks.add(task)
        task.add_done_callback(self._tasks.discard)

    async def _listen(self) -> None:
        async for message in self._socket:
            data = json.loads(message.data)
            if data["type"] == "event":
                tell(data["id"], event=data["event"])
            elif data.get("success"):
                tell(data["id"], answer=data["result"])
            else:
                tell(data["id"], error=data["error"]["message"])

    async def rest(self, number: int, method: str, path: str, body: object) -> None:
        status, answer = await self._renewed(method, path, json=body)
        if status < 400:
            tell(number, answer=answer)
        else:
            tell(number, error=f"{path} answered {status}: {answer}")

    async def upload(self, number: int, name: str, text: str) -> None:
        form = aiohttp.FormData()
        form.add_field("file", text, filename=name, content_type="application/json")
        status, answer = await self._renewed("POST", "/api/file_upload", data=form)
        if status == 200:
            tell(number, answer=answer["file_id"])
        else:
            tell(number, error=f"the upload was answered with {status}")

    async def take(self, line: str) -> None:
        """
        Args:
            line: one question of the wizard.
        """
        question = json.loads(line)
        number, call = question.pop("id"), question.pop("call")
        try:
            if call == "ws":
                await self._socket.send_json({"id": number, **question["message"]})
            elif call == "save":
                save(question["name"], question["text"])
                tell(number, answer=None)
            elif call == "integrations":
                tell(number, answer=integrations())
            else:
                calls = {"login": self.login, "rest": self.rest, "upload": self.upload}
                await calls[call](number, **question)
        except (
            aiohttp.ClientError,
            OSError,
            LookupError,
            AttributeError,
            TypeError,
        ) as err:
            tell(number, error=f"{type(err).__name__}: {err}")

    async def close(self) -> None:
        if self._refresh is not None:
            gone = {"token": self._refresh}
            await self._http("POST", "/auth/revoke", data=gone)


def save(name: str, text: str) -> None:
    """
    Args:
        name: policy.yml or secrets.yml.
        text: its content.

    Raises:
        OSError: the name is another one or the folder cannot be written.
    """
    if name not in FILES:
        raise OSError(f"{name} is not one of {', '.join(FILES)}")
    FOLDER.mkdir(mode=0o700, exist_ok=True)
    fresh = FOLDER / f".{name}.new"
    fresh.touch(mode=0o600)
    fresh.write_text(text, encoding="utf-8")
    os.replace(fresh, FOLDER / name)


def integrations() -> list[dict[str, object]]:
    found = []
    for kind, matchers in ZEROCONF.items():
        for matcher in matchers:
            path = INTEGRATIONS / matcher["domain"] / "manifest.json"
            manifest = json.loads(path.read_text(encoding="utf-8"))
            about = {"title": manifest["name"], "class": manifest.get("iot_class")}
            found.append({"kind": kind, **matcher, **about})
    return found


async def main() -> None:
    loop = asyncio.get_running_loop()
    async with aiohttp.ClientSession() as session:
        bridge = Bridge(session)
        tell(0, answer="ready")
        while line := await loop.run_in_executor(None, sys.stdin.readline):
            await bridge.take(line)
        await bridge.close()


asyncio.run(main())
