import json

import board as boards
import releases

PAUSE = 30 * 60
MOST_OFFERS = 5
SILENT = json.dumps({"wakeAgent": False})
CLOUD = "walle/podcast/render"


def papers(name: str, job: dict) -> str | None:
    if job["state"] == "verified" and job["kind"] == "film" and not job["replaces"] and (lacking := releases.missing_papers(job)):
        return f"PAPERS {name}: write and check {', '.join(lacking)} for {job['output']}, then `set {name}`"
    return None


def station_step(name: str, job: dict, now: float) -> str | None:
    order = job["order"]
    if job["state"] == "assigned" and not job["submitted"]:
        return f"SEND {name}: cloud_page.send_order orders/{order} to {CLOUD}/auftraege/{order}, then `mark {name} submitted {order}`"
    is_due = job["submitted"] and (job["heard"] or now > job["submitted"] + 60 * job["minutes"])
    if job["state"] in ("assigned", "running") and is_due:
        return f"FETCH {name}: cloud_page.fetch_result {CLOUD}/ergebnisse/{order} to results/{order}; nothing there is no error"
    return None


def release_step(name: str, job: dict) -> str | None:
    if job["state"] == "verified" and job["kind"] == "film" and not releases.missing_papers(job) and not boards.closed(job, "upload"):
        if job["replaces"]:
            return f"REPLACE {name}: look at samples of the film, then put {job['output']} under {job['replaces']}, then `mark {name} replaced {job['replaces']}`"
        return f"UPLOAD {name}: look at samples of the film, then `sheet {name}`, peertube_page.upload, then `mark {name} uploaded UUID MOMENT`"
    if job["state"] == "uploaded-private" and job["date"] and not boards.closed(job, "public"):
        return f"SCHEDULE {name}: peertube_page.schedule {job['uuid']} {job['date']}, then `mark {name} scheduled {job['date']}`"
    return None


def preview_step(name: str, job: dict) -> str | None:
    if job["kind"] == "film" and job["state"] in ("verified", "uploaded-private", "scheduled") and not job["preview"]:
        return f"PREVIEW {name}: cloud_page.preview {job['output']}, then `mark {name} preview LINK`"
    return None


def boost_step(name: str, job: dict) -> str | None:
    if job["boost"] == "by hand":
        return f"BOOST {name}: the gallery {job['gallery']} is unlisted, boost it by hand, then `mark {name} boosted {job['gallery']}`"
    return None


def errands(board: dict) -> list[str]:
    letters = [
        f"LETTER {name}: cloud_page.send_letter letters/{name}, then `mark {name} delivered`"
        for name, letter in board["letters"].items()
        if not letter["delivered"]
    ]
    files = [
        f"DELIVER {name}: cloud_page.preview {entry['file']}, then `mark {name} handed LINK`"
        for name, entry in board["files"].items()
        if not entry["link"]
    ]
    return letters + files


def wanted(board: dict, now: float) -> list[str]:
    """Returns:
        One line for each thing that needs a signed-in browser or judgement, the most important first.
    """
    order = sorted(board["jobs"], key=lambda name: boards.RANKS.index(board["jobs"][name]["rank"]))
    makers = (lambda name, job: station_step(name, job, now), release_step, preview_step, papers, boost_step)
    return errands(board) + [line for make in makers for name in order if (line := make(name, board["jobs"][name]))]


def forget(board: dict, keys: set[str]) -> None:
    """Forget the counts of steps that are done, so that the same step for a later order starts anew."""
    for key in [key for key in board["offers"] if not key.startswith("gallery ") and key not in keys]:
        del board["offers"][key]
        if f"stuck {key}" in board["told"]:
            board["told"].remove(f"stuck {key}")


def offer(board: dict, now: float) -> str:
    """Returns:
        The next step for the agent. A step that stays undone comes back later and later, and after the last time
        the operator is told instead.
    """
    lines = {line.split(":")[0]: line for line in wanted(board, now)}
    forget(board, set(lines))
    for key, line in lines.items():
        past = board["offers"].setdefault(key, {"count": 0, "last": 0})
        if past["count"] >= MOST_OFFERS:
            boards.tell(board, f"stuck {key}", f"⚠️ Dieser Schritt klappt nicht von allein: {key}")
        elif now >= past["last"] + PAUSE * 2 ** max(0, past["count"] - 1):
            past.update(count=past["count"] + 1, last=now)
            return line
    return SILENT
