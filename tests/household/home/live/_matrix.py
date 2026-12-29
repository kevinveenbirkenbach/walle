import asyncio
import contextlib
import json
import ssl
import sys
import time

from aiohttp import web

NOTES: list[dict] = []
CHANGED = asyncio.Condition()


def _who(request: web.Request) -> str:
    return request.headers["Authorization"].removeprefix("Bearer ")


async def _add(sender: str, content: dict) -> str:
    async with CHANGED:
        event_id = f"${len(NOTES) + 1}"
        NOTES.append(
            {
                "event_id": event_id,
                "type": "m.room.message",
                "sender": sender,
                "origin_server_ts": int(time.time() * 1000),
                "content": {"msgtype": "m.text", **content},
            }
        )
        CHANGED.notify_all()
    return event_id


async def send(request: web.Request) -> web.Response:
    event_id = await _add(_who(request), await request.json())
    return web.json_response({"event_id": event_id})


async def sync(request: web.Request) -> web.Response:
    since = int(request.query["since"]) if "since" in request.query else 0
    seconds = int(request.query["timeout"]) / 1000
    room = json.loads(request.query["filter"])["room"]["rooms"][0]
    async with CHANGED:
        with contextlib.suppress(TimeoutError):
            async with asyncio.timeout(seconds):
                await CHANGED.wait_for(lambda: len(NOTES) > since)
    events = {"timeline": {"events": NOTES[since:]}}
    return web.json_response(
        {"next_batch": str(len(NOTES)), "rooms": {"join": {room: events}}}
    )


async def log(_request: web.Request) -> web.Response:
    return web.json_response(NOTES)


def main() -> None:
    certificate, key = sys.argv[1:]
    context = ssl.create_default_context(ssl.Purpose.CLIENT_AUTH)
    context.load_cert_chain(certificate, key)
    app = web.Application()
    base = "/_matrix/client/v3"
    app.router.add_put(f"{base}/rooms/{{room}}/send/m.room.message/{{number}}", send)
    app.router.add_get(f"{base}/sync", sync)
    app.router.add_get("/log", log)
    web.run_app(app, port=8448, ssl_context=context)


main()
