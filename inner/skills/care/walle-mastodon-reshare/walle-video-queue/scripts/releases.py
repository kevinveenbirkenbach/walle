import importlib
import re
import sys
import urllib.error
from datetime import datetime, time, timedelta, timezone
from pathlib import Path
from zoneinfo import ZoneInfo

import board as boards
import checks

sys.path += [str(Path(__file__).resolve().parents[4] / "home/walle-media-render/walle-podcast-make/scripts"), "/opt/data/scripts"]

desk = importlib.import_module("podcast_desk")
HOUR = time(16, tzinfo=ZoneInfo("Europe/Berlin"))
PAPERS = ("title", "language", "recorded", "channel", "consent", "description", "captions", "cover")
FILES = ("description", "captions", "cover")
PUBLIC, PRIVATE = 1, 3
LATE = 3 * 3600
LEAD = timedelta(minutes=10)


def missing_papers(job: dict) -> list[str]:
    """Returns:
        What an upload still lacks: words that somebody has to write and check.
    """
    empty = [field for field in PAPERS if not job[field].strip()]
    return empty + [field for field in FILES if field not in empty and not checks.is_whole(Path(job[field]))]


def on_the_way(board: dict) -> list[dict]:
    return [job for job in board["jobs"].values() if job["state"] in ("uploaded-private", "scheduled")]


def berlin(now: float) -> datetime:
    return datetime.fromtimestamp(now, HOUR.tzinfo)


def day_of(moment: str) -> str:
    return datetime.fromisoformat(moment).astimezone(HOUR.tzinfo).date().isoformat()


def utc(moment: datetime) -> str:
    return moment.astimezone(timezone.utc).isoformat(timespec="seconds").replace("+00:00", "Z")


def free_moment(board: dict, topical: bool, now: float) -> str:
    """Returns:
        The first release hour with room that is not about to pass: one film a day, two when the queue is
        too full, a topical one in an hour.
    """
    start = berlin(now)
    if topical:
        return utc(start + timedelta(hours=1))
    taken = [day_of(job["date"]) for job in on_the_way(board) if job["date"]]
    taken += [item["published"] for item in desk.load()["episodes"].values()]
    limit = 2 if len(on_the_way(board)) > desk.FULL_QUEUE else 1
    soonest = start + LEAD
    day = soonest.date() + timedelta(days=soonest.timetz() >= HOUR)
    while taken.count(day.isoformat()) >= limit:
        day += timedelta(days=1)
    return utc(datetime.combine(day, HOUR))


def check_film(board: dict, name: str) -> dict:
    """Returns:
        The job, when its film may go to PeerTube.

    Raises:
        Refused: the file is not the checked one, or a paper or a yes is missing.
    """
    job = boards.find(board, name)
    if job["kind"] != "film" or job["state"] != "verified":
        raise boards.Refused(f"{name} is no checked film")
    if missing_papers(job) or boards.closed(job, "upload"):
        raise boards.Refused(f"{name} lacks: {missing_papers(job) + boards.closed(job, 'upload')}")
    if checks.digest(Path(job["output"])) != job["proof"]["sha256"]:
        raise boards.Refused(f"the file of {name} changed after its check")
    return job


def check_upload(board: dict, name: str) -> dict:
    """Returns:
        The job, when it may be uploaded now.

    Raises:
        Refused: check_film refuses it, it belongs to a public video, or the title or its number is taken.
    """
    job = check_film(board, name)
    if job["replaces"]:
        raise boards.Refused(f"{name} replaces a public film")
    waiting = [other["title"] for other in on_the_way(board)]
    if job["title"] in waiting:
        raise boards.Refused("a video of this title is uploaded already")
    if job["channel"] == desk.CHANNEL:
        desk.check_title(job["title"], desk.channel_titles() + waiting)
    return job


def check_replacement(board: dict, name: str) -> dict:
    """Returns:
        The job, when its film may go under the address of a public video, where everybody sees it at once.
    """
    job = check_film(board, name)
    if not job["replaces"] or boards.closed(job, "public"):
        raise boards.Refused(f"{name} may not replace a public film: {boards.closed(job, 'public')}")
    return job


def papers_of(job: dict) -> dict:
    """Returns:
        The description as text, the language, and the paths of captions and cover.
    """
    text = Path(job["description"]).read_text(encoding="utf-8")
    return {"description": text, **{key: job[key] for key in ("language", "captions", "cover")}}


def sheet(board: dict, name: str, now: float) -> dict:
    """Returns:
        All that the upload page needs. The video is private; when nothing is open, PeerTube itself makes it public
        at the given moment. A topical one gets its moment after the upload, which may take longer than its hour.
    """
    job = check_upload(board, name)
    moment = free_moment(board, job["topical"], now)
    fields = {
        "name": job["title"], "privacy": PRIVATE, "language": job["language"], "tags": job["tags"],
        "description": Path(job["description"]).read_text(encoding="utf-8"), "waitTranscoding": True,
        "commentsPolicy": 1, "downloadEnabled": True, "originallyPublishedAt": f"{job['recorded']}T12:00:00.000Z",
        "filename": Path(job["output"]).name,
    }
    if not job["topical"] and not boards.closed(job, "public"):
        fields |= {"scheduleUpdate[updateAt]": moment, "scheduleUpdate[privacy]": PUBLIC}
    files = {key: job[key] for key in ("output", "captions", "cover")}
    return {"moment": moment, "channel": job["channel"], "fields": fields, "language": job["language"], **files}


def note_upload(board: dict, name: str, uuid: str, moment: str) -> None:
    """Args:
        board: the board.
        name: the job.
        uuid: the video, after the page read it back as private.
        moment: when PeerTube makes it public, empty when it was uploaded without a date.
    """
    if not re.fullmatch(r"[0-9a-f]{8}(-[0-9a-f]{4}){3}-[0-9a-f]{12}", uuid):
        raise boards.Refused("this is no uuid")
    check_upload(board, name).update(uuid=uuid, date=moment, state="scheduled" if moment else "uploaded-private")


def note_publication(board: dict, name: str, now: float) -> None:
    """Note a release that happens now. `watch` looks for the public video, as after a date.

    Raises:
        Refused: the video is not on PeerTube yet, public already, or a yes is missing.
    """
    job = boards.find(board, name)
    if job["state"] not in ("uploaded-private", "scheduled") or boards.closed(job, "public"):
        raise boards.Refused(f"{name} may not become public now")
    job.update(date=utc(berlin(now)), state="scheduled")


def note_replacement(board: dict, name: str, url: str, now: float) -> None:
    """Raises:
        Refused: the public video has not the length of the new film.
    """
    job = boards.find(board, name)
    if job["state"] != "verified" or url != job["replaces"]:
        raise boards.Refused("this job replaces another video")
    video = desk.fetch("videos/" + url.rsplit("/", 1)[-1])
    if (video["privacy"]["id"], video["state"]["id"]) != (PUBLIC, 1) or abs(video["duration"] - job["proof"]["seconds"]) > 1:
        raise boards.Refused("the public video is not the new film")
    if not video.get("inputFileUpdatedAt"):
        raise boards.Refused("PeerTube says that the file was never replaced")
    job.update(url=url, date=utc(berlin(now)), state="public")


def take_over(name: str, job: dict, url: str, day: str) -> None:
    """Write a public episode into the list of the podcast desk, which numbers and counts them."""
    with desk.locked():
        state = desk.load()
        if name not in state["episodes"]:
            facts = {field: job[field] for field in ("title", "recorded", "guest", "topical", "language")}
            desk.add(state, name, facts | {"description": Path(job["description"]).read_text(encoding="utf-8")})
            desk.ready(state, name, job["output"], job["consent"])
        if not state["episodes"][name]["url"]:
            desk.published(state, name, url, day)
            desk.save(state)


def look_up(board: dict, name: str, now: float) -> None:
    """Ask PeerTube without a login whether a due video is public, and note it only then."""
    job = board["jobs"][name]
    try:
        video = desk.fetch(f"videos/{job['uuid']}")
    except urllib.error.HTTPError as error:
        if error.code in (401, 403, 404):
            return
        raise
    if (video["privacy"]["id"], video["state"]["id"], video["name"]) != (PUBLIC, 1, job["title"]):
        return
    url = f"{desk.PEERTUBE}/w/{video['shortUUID']}"
    if job["channel"] == desk.CHANNEL:
        take_over(name, job, url, berlin(now).date().isoformat())
    job.update(url=url, state="public")
    boards.tell(board, f"public {name}", f"🎬 „{job['title']}“ ist öffentlich: {url}")


def seconds(moment: str) -> float:
    return datetime.fromisoformat(moment).timestamp()


def plan(board: dict, job: dict, now: float) -> None:
    if not boards.closed(job, "public") and (not job["date"] or seconds(job["date"]) < now):
        job["date"] = free_moment(board, job["topical"], now)


def watch(board: dict, name: str, now: float) -> None:
    """Look for a due video, and tell the operator when it stays hidden."""
    job = board["jobs"][name]
    if seconds(job["date"]) > now:
        return
    try:
        look_up(board, name, now)
    except (OSError, desk.Refused) as error:
        boards.tell(board, f"look {name} {berlin(now).date()}", f"⚠️ „{job['title']}“ ließ sich nicht prüfen: {error}")
    if job["state"] == "scheduled" and now > seconds(job["date"]) + LATE:
        boards.tell(board, f"overdue {name}", f"⏳ „{job['title']}“ sollte seit {job['date']} öffentlich sein und ist es nicht.")


def step(board: dict, now: float) -> None:
    """Give each approved private video a date and note each one that became public."""
    for name, job in board["jobs"].items():
        if job["state"] == "uploaded-private":
            plan(board, job, now)
        elif job["state"] == "scheduled":
            watch(board, name, now)
