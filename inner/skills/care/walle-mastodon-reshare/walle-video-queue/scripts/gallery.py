import importlib
import sys
from pathlib import Path

import board as boards

SKILL = Path(__file__).resolve().parents[2]
sys.path += [str(SKILL / "walle-daily-post/scripts"), str(SKILL.parent / "walle-mastodon-login/scripts"), "/opt/data/scripts"]
LONGEST = 500
MOST_TRIES = 3


def words(job: dict) -> str:
    """Returns:
        The caption with the address of the film.

    Raises:
        Refused: it is longer than a later edit allows.
    """
    text = f"{Path(job['caption']).read_text(encoding='utf-8').strip()}\n\n{job['url']}"
    if len(text) > LONGEST:
        raise boards.Refused(f"the caption has {len(text)} of {LONGEST} characters")
    return text


def post(api, client, name: str, job: dict) -> dict:
    """Args:
        api: the module pixelfed_api.
        client: its connected client.
        name: the job.
        job: a public film with cards, each a dict with file and alt.

    Returns:
        The post, the earlier one when the film has a gallery already.
    """
    text = words(job)
    for status in client.recent():
        if job["url"] in status["content"]:
            return status
    media = []
    for card in job["cards"]:
        body, kind = api.form_data({"description": card["alt"]}, Path(card["file"]).read_bytes())
        media.append(client._send("v1/media", body, {"Content-Type": kind})["id"])
    return client.post("v1/statuses", f"walle-gallery-{name}", {"status": text, "media_ids": media, "visibility": "public"})


def due(board: dict) -> list[str]:
    return [name for name, job in board["jobs"].items() if job["state"] == "public" and job["cards"] and not job["gallery"]]


def step(board: dict) -> None:
    """Post the gallery of each film that became public. The hourly job of walle-mastodon-reshare boosts both."""
    names = [name for name in due(board) if board["offers"].get(f"gallery {name}", {"count": 0})["count"] < MOST_TRIES]
    if not names:
        return
    api = importlib.import_module("pixelfed_api")
    for name in names:
        job = board["jobs"][name]
        tries = board["offers"].setdefault(f"gallery {name}", {"count": 0, "last": 0})
        tries["count"] += 1
        try:
            status = post(api, api.connect(), name, job)
        except (api.account_api.ApiError, api.LoginError, boards.Refused, OSError) as error:
            boards.tell(board, f"gallery {name}", f"⚠️ Die Galerie zu „{job['title']}“ ging nicht raus: {error}")
            continue
        job["gallery"] = status["url"]
        job["boost"] = "" if status["visibility"] == "public" else "by hand"
