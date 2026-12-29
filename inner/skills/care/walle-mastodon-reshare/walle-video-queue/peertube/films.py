import json
import re
import time
from datetime import datetime, timedelta, timezone
from pathlib import Path

ORIGIN = "https://video.veen.world"
API = "/api/v1/"
START = API + "videos/upload-resumable"
PIECE = 1024 * 1024
PUBLIC, PRIVATE = 1, 3
PUBLISHED = 1
MARGIN = timedelta(minutes=5)


class Problem(Exception):
    pass


def need(answer: dict, *allowed: int) -> dict:
    if answer["status"] not in allowed:
        raise Problem(f"PeerTube answers HTTP {answer['status']}: {answer['body'][:200]!r}")
    return answer


def read(ask, path: str) -> dict:
    """Args:
        ask: sends one request as walle: method, path, and headers, data or form by name. access.Door does it over the
            API, peertube_page.door through a signed-in page. Its answer holds status, body, location and range.
        path: the address below API.
    """
    return json.loads(need(ask("GET", API + path), 200)["body"])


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
        {"field": name, "name": Path(path).name, "type": kind, "data": Path(path).read_bytes()}
        for name, (path, kind) in files.items()
    ]
    return {"fields": pairs, "files": parts}


def cover_files(cover: str) -> dict:
    return dict.fromkeys(("thumbnailfile", "previewfile"), (cover, "image/jpeg"))


def own_videos(ask) -> list[dict]:
    videos = []
    while True:
        part = read(ask, f"users/me/videos?count=50&start={len(videos)}")
        videos += part["data"]
        if len(videos) >= part["total"] or not part["data"]:
            return videos


def passed(moment: str) -> bool:
    """Returns:
        True when the release moment is over or so close that PeerTube might publish the film at once.
    """
    return bool(moment) and datetime.fromisoformat(moment) < datetime.now(timezone.utc) + MARGIN


def announced(film: Path) -> dict:
    return {"X-Upload-Content-Length": str(film.stat().st_size), "X-Upload-Content-Type": "video/mp4"}


def place(answer: dict, start: str) -> str:
    """Returns:
        The address below the server that takes the pieces of the film.
    """
    where = re.sub(r"^(https?:)?//[^/]+", "", need(answer, 200, 201)["location"])
    if not where.startswith(start):
        raise Problem("the upload goes to another place")
    return where


def keep(memory: Path, state: dict) -> None:
    memory.parent.mkdir(exist_ok=True)
    memory.write_text(json.dumps(state), encoding="utf-8")


def begin(ask, sheet: dict) -> dict:
    """Start an upload, unless a video of this title exists, private ones included."""
    moment = sheet["fields"].get("scheduleUpdate[updateAt]", "")
    if passed(moment):
        raise Problem("the release moment passed, start the upload again with a new day from `sheet`")
    if any(video["name"] == sheet["fields"]["name"] for video in own_videos(ask)):
        raise Problem("a video of this title exists already")
    me = read(ask, "users/me")
    channels = [channel["id"] for channel in me["videoChannels"] if channel["name"] == sheet["channel"]]
    if me["username"] != "walle" or len(channels) != 1:
        raise Problem("this is another account or channel")
    wish = form(sheet["fields"] | {"channelId": channels[0]}, cover_files(sheet["cover"]))
    answer = ask("POST", START, headers=announced(Path(sheet["output"])), form=wish)
    return {"path": place(answer, START), "moment": moment, "uuid": ""}


def resume(ask, sheet: dict, kept: str) -> dict:
    """Args:
        ask: see read.
        sheet: see upload.
        kept: see upload. The title of the job must not change while this file does not exist yet.

    Returns:
        The state of the upload, which has begun.
    """
    memory = Path(kept)
    if memory.exists():
        return json.loads(memory.read_text(encoding="utf-8"))
    state = begin(ask, sheet)
    keep(memory, state)
    return state


def send(ask, film: Path, state: dict, seconds: int) -> dict:
    """Args:
        ask: see read.
        film: the file.
        state: path of the upload and the moment of the release, empty without one.
        seconds: how long this call may send.

    Returns:
        The last answer. Its status is 308 when the time or the release moment is over before the film is there.
    """
    size, end = film.stat().st_size, time.monotonic() + seconds
    answer = ask("PUT", state["path"], headers={"Content-Range": f"bytes */{size}"}, data=b"")
    if answer["status"] in (404, 410):
        raise Problem("PeerTube no longer knows this upload; see whether the film is there before you delete its file in uploads")
    with film.open("rb") as file:
        while need(answer, 200, 308)["status"] == 308 and time.monotonic() < end and not passed(state["moment"]):
            start = int(answer["range"].rsplit("-", 1)[1]) + 1 if answer["range"] else 0
            file.seek(start)
            data = file.read(PIECE)
            span = {"Content-Range": f"bytes {start}-{start + len(data) - 1}/{size}", "Content-Type": "application/octet-stream"}
            answer = ask("PUT", state["path"], headers=span, data=data)
    return answer


def set_captions(ask, uuid: str, language: str, captions: str) -> None:
    texts = form({}, {"captionfile": (captions, "application/x-subrip")})
    need(ask("PUT", f"{API}videos/{uuid}/captions/{language}", form=texts), 204)


def upload(ask, sheet: dict, kept: str, seconds: int) -> list[str]:
    """Args:
        ask: see read.
        sheet: the answer of `video_queue.py sheet NAME`.
        kept: file that remembers the upload, uploads/NAME.json of the queue. The upload has begun, see resume.
        seconds: how long this call may send.

    Returns:
        The uuid and the moment of its release for `mark NAME uploaded`, an empty list when the call has to be repeated.
    """
    memory = Path(kept)
    state = json.loads(memory.read_text(encoding="utf-8"))
    if not state["uuid"]:
        answer = send(ask, Path(sheet["output"]), state, seconds)
        if answer["status"] == 308 and passed(state["moment"]):
            memory.unlink()
            raise Problem("the release moment passed before the film was there, start the upload again with a new day from `sheet`")
        if answer["status"] == 308:
            return []
        state["uuid"] = json.loads(answer["body"])["video"]["uuid"]
        keep(memory, state)
    set_captions(ask, state["uuid"], sheet["language"], sheet["captions"])
    video = read(ask, f"videos/{state['uuid']}")
    if (video["privacy"]["id"], video["name"]) != (PRIVATE, sheet["fields"]["name"]):
        raise Problem("the uploaded video is not the private one that was ordered")
    return [state["uuid"], *([state["moment"]] if state["moment"] else [])]


def begin_replacement(ask, video: str, film: Path) -> dict:
    uuid = read(ask, f"videos/{video}")["uuid"]
    start = f"{API}videos/{uuid}/source/replace-resumable"
    heads = announced(film) | {"Content-Type": "application/json"}
    answer = ask("POST", start, headers=heads, data=json.dumps({"filename": film.name}).encode())
    return {"path": place(answer, start), "moment": "", "uuid": uuid, "whole": False}


def replace(ask, job: dict, kept: str, seconds: int) -> str:
    """Args:
        ask: see read.
        job: output is the new file, replaces the address of the video that gets it.
        kept: file that remembers the upload, uploads/NAME.json of the queue.
        seconds: how long this call may send.

    Returns:
        The uuid of the video that has the new file, empty when the call has to be repeated.
    """
    memory, film = Path(kept), Path(job["output"])
    if memory.exists():
        state = json.loads(memory.read_text(encoding="utf-8"))
    else:
        state = begin_replacement(ask, job["replaces"].rsplit("/", 1)[-1], film)
        keep(memory, state)
    if not state["whole"]:
        state["whole"] = send(ask, film, state, seconds)["status"] == 200
        keep(memory, state)
    return state["uuid"] if state["whole"] else ""


def is_converted(ask, uuid: str) -> bool:
    return read(ask, f"videos/{uuid}")["state"]["id"] == PUBLISHED


def set_papers(ask, uuid: str, papers: dict) -> None:
    """Args:
        ask: see read.
        uuid: the video.
        papers: description as text, language, and the paths of captions and cover.

    Raises:
        Problem: PeerTube refuses one of them or shows another description afterwards.
    """
    wish = form({"description": papers["description"]}, cover_files(papers["cover"]))
    need(ask("PUT", f"{API}videos/{uuid}", form=wish), 204)
    set_captions(ask, uuid, papers["language"], papers["captions"])
    if read(ask, f"videos/{uuid}")["description"].strip() != papers["description"].strip():
        raise Problem("PeerTube did not keep the description")


def schedule(ask, uuid: str, moment: str) -> str:
    """Returns:
        The moment at which PeerTube makes the private video public, read back from it.
    """
    if passed(moment):
        raise Problem("the release moment passed, the next `tick` gives a new one")
    wish = form({"scheduleUpdate[updateAt]": moment, "scheduleUpdate[privacy]": PUBLIC}, {})
    need(ask("PUT", f"{API}videos/{uuid}", form=wish), 204)
    plan = read(ask, f"videos/{uuid}").get("scheduledUpdate")
    if not plan or plan["updateAt"][:16] != moment[:16]:
        raise Problem("PeerTube did not keep the date")
    return moment


def publish(ask, uuid: str) -> None:
    need(ask("PUT", f"{API}videos/{uuid}", form=form({"privacy": PUBLIC}, {})), 204)
    if read(ask, f"videos/{uuid}")["privacy"]["id"] != PUBLIC:
        raise Problem("PeerTube did not make the video public")
