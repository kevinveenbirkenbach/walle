import json
import re
import time
from datetime import datetime, timedelta, timezone
from pathlib import Path

import page

ORIGIN = "https://video.veen.world"
API = "/api/v1/"
START = API + "videos/upload-resumable"
PIECE = 1024 * 1024
PRIVATE = 3
MARGIN = timedelta(minutes=5)


def ask(js, method: str, path: str, **more) -> dict:
    return page.ask(js, ORIGIN, method, path, **more)


def read(js, path: str) -> dict:
    return json.loads(page.need(ask(js, "GET", API + path), 200)["body"])


def form(fields: dict, files: dict) -> dict:
    """Args:
        fields: the text fields; a list becomes numbered fields.
        files: field name to a pair of path and media type.
    """
    pairs = []
    for name, value in fields.items():
        if isinstance(value, list):
            pairs += [[f"{name}[{number}]", one] for number, one in enumerate(value)]
        else:
            pairs.append([name, str(value).lower() if isinstance(value, bool) else str(value)])
    parts = [
        {"field": name, "name": Path(path).name, "type": kind, "data": page.coded(Path(path).read_bytes())}
        for name, (path, kind) in files.items()
    ]
    return {"fields": pairs, "files": parts}


def own_videos(js) -> list[dict]:
    videos = []
    while True:
        part = read(js, f"users/me/videos?count=50&start={len(videos)}")
        videos += part["data"]
        if len(videos) >= part["total"] or not part["data"]:
            return videos


def passed(moment: str) -> bool:
    """Returns:
        True when the release moment is over or so close that PeerTube might publish the film at once.
    """
    return bool(moment) and datetime.fromisoformat(moment) < datetime.now(timezone.utc) + MARGIN


def begin(js, sheet: dict, kept: Path) -> dict:
    """Start an upload, unless a video of this title exists, private ones included."""
    moment = sheet["fields"].get("scheduleUpdate[updateAt]", "")
    if passed(moment):
        raise page.PageError("the release moment passed, run `sheet NAME` again for a new day")
    if any(video["name"] == sheet["fields"]["name"] for video in own_videos(js)):
        raise page.PageError("a video of this title exists already")
    me = read(js, "users/me")
    channels = [channel["id"] for channel in me["videoChannels"] if channel["name"] == sheet["channel"]]
    if me["username"] != "walle" or len(channels) != 1:
        raise page.PageError("this is another account or channel")
    cover = (sheet["cover"], "image/jpeg")
    body = form(sheet["fields"] | {"channelId": channels[0]}, {"thumbnailfile": cover, "previewfile": cover})
    size = {"X-Upload-Content-Length": str(Path(sheet["output"]).stat().st_size), "X-Upload-Content-Type": "video/mp4"}
    answer = page.need(ask(js, "POST", START, headers=size, form=body), 201)
    where = re.sub(r"^(https?:)?//[^/]+", "", answer["location"])
    if not where.startswith(START):
        raise page.PageError("the upload goes to another place")
    state = {"path": where, "moment": moment, "uuid": ""}
    kept.parent.mkdir(exist_ok=True)
    kept.write_text(json.dumps(state), encoding="utf-8")
    return state


def send(js, sheet: dict, state: dict, seconds: int) -> str:
    """Returns:
        The uuid of the video, empty when the time or the release moment is over before the film is there.
    """
    path = Path(sheet["output"])
    size, end = path.stat().st_size, time.monotonic() + seconds
    answer = page.need(ask(js, "PUT", state["path"], headers={"Content-Range": f"bytes */{size}"}, data=b""), 200, 308)
    with path.open("rb") as file:
        while answer["status"] == 308 and time.monotonic() < end and not passed(state["moment"]):
            start = int(answer["range"].rsplit("-", 1)[1]) + 1 if answer["range"] else 0
            file.seek(start)
            data = file.read(PIECE)
            span = {"Content-Range": f"bytes {start}-{start + len(data) - 1}/{size}", "Content-Type": "application/octet-stream"}
            answer = page.need(ask(js, "PUT", state["path"], headers=span, data=data), 200, 308)
    return json.loads(answer["body"])["video"]["uuid"] if answer["status"] == 200 else ""


def upload(js, sheet: dict, kept: str, seconds: int) -> list[str]:
    """Args:
        js: the helper of the page.
        sheet: the answer of `video_queue.py sheet NAME`.
        kept: file that remembers the upload, uploads/NAME.json of the queue.
        seconds: how long this call may send.

    Returns:
        The uuid and the moment of its release for `mark NAME uploaded`, an empty list when the call has to be repeated.
    """
    memory = Path(kept)
    state = json.loads(memory.read_text(encoding="utf-8")) if memory.exists() else begin(js, sheet, memory)
    state["uuid"] = state["uuid"] or send(js, sheet, state, seconds)
    memory.write_text(json.dumps(state), encoding="utf-8")
    if not state["uuid"]:
        if passed(state["moment"]):
            memory.unlink()
            raise page.PageError("the release moment passed before the film was there, run `sheet NAME` again for a new day")
        return []
    texts = form({}, {"captionfile": (sheet["captions"], "application/x-subrip")})
    page.need(ask(js, "PUT", f"{API}videos/{state['uuid']}/captions/{sheet['language']}", form=texts), 204)
    video = read(js, f"videos/{state['uuid']}")
    if (video["privacy"]["id"], video["name"]) != (PRIVATE, sheet["fields"]["name"]):
        raise page.PageError("the uploaded video is not the private one that was ordered")
    return [state["uuid"], *([state["moment"]] if state["moment"] else [])]


def schedule(js, uuid: str, moment: str) -> str:
    """Returns:
        The moment at which PeerTube makes the private video public, read back from it.
    """
    wish = form({"scheduleUpdate[updateAt]": moment, "scheduleUpdate[privacy]": 1}, {})
    page.need(ask(js, "PUT", f"{API}videos/{uuid}", form=wish), 204)
    plan = read(js, f"videos/{uuid}").get("scheduledUpdate")
    if not plan or plan["updateAt"][:16] != moment[:16]:
        raise page.PageError("PeerTube did not keep the date")
    return moment
