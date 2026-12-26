import json
import re
import shutil
from datetime import datetime, timezone
from pathlib import Path

import board as boards
import checks

PICTURE = ("erstes_bild", "letztes_bild", "bilder_pro_sekunde", "breite", "hoehe")
DONE, FAILED, SUMS = "FERTIG", "FEHLER.txt", "SHA256SUMS"
RESULT = {"bilder.mp4", "protokoll.json"}
LINE = re.compile(r"([0-9a-f]{64}) [ *](.+)")
LEAST_PATIENCE = 60
AT_WORK = ("assigned", "running", "rendered")


def pack(job: dict, name: str, home: Path, now: float) -> str:
    """Args:
        job: a job for the film station; source holds the page and all it needs, picture the numbers of the order.
        name: its name.
        home: the folder of the queue.
        now: the time in seconds.

    Returns:
        The name of the order. It lies in orders/, without the mark FERTIG, which the upload sets last.
    """
    day = datetime.fromtimestamp(now, timezone.utc)
    order = f"{day:%Y-%m-%d}_{name}-{day:%H%M%S}"
    folder = home / "orders" / order
    source = Path(job["source"])
    if not (source / job["picture"]["seite"]).is_file():
        raise boards.Refused(f"{name}: the page is missing")
    shutil.copytree(source, folder / "quelle")
    paper = {"name": order, "seite": job["picture"]["seite"], **{key: job["picture"][key] for key in PICTURE}}
    (folder / "auftrag.json").write_text(json.dumps(paper, indent=2), encoding="utf-8")
    files = sorted(path for path in folder.rglob("*") if path.is_file())
    sums = "".join(f"{checks.digest(path)}  {path.relative_to(folder).as_posix()}\n" for path in files)
    (folder / SUMS).write_text(sums, encoding="utf-8")
    return order


def listed(folder: Path) -> dict[str, str]:
    """Returns:
        File name to checksum, as the list of the result says.
    """
    lines = [LINE.fullmatch(line) for line in (folder / SUMS).read_text(encoding="utf-8").splitlines()]
    if not all(lines):
        raise checks.Bad("the list of checksums is broken")
    return {match[2]: match[1] for match in lines}


def check_sums(folder: Path) -> None:
    wanted = listed(folder)
    if wanted.keys() != RESULT:
        raise checks.Bad("the list of checksums names other files")
    for name, value in wanted.items():
        if not (folder / name).is_file() or checks.digest(folder / name) != value:
            raise checks.Bad(f"the checksum of {name} is wrong")


def accept(job: dict, home: Path) -> dict:
    """Args:
        job: a job whose result was fetched.
        home: the folder of the queue.

    Returns:
        The proof, after the clip was copied to the output of the job.

    Raises:
        Bad: the result is not whole or does not belong to this order.
    """
    result, order = home / "results" / job["order"], home / "orders" / job["order"]
    check_sums(result)
    receipt = json.loads((result / "protokoll.json").read_text(encoding="utf-8"))
    expected = {key: job["picture"][key] for key in PICTURE}
    expected |= {"auftrag": job["order"], "auftrag_sha256sums": checks.digest(order / SUMS)}
    if any(receipt.get(key) != value for key, value in expected.items()):
        raise checks.Bad("the receipt belongs to another order")
    found = checks.streams(result / "bilder.mp4", "-count_frames")
    pictures = expected["letztes_bild"] - expected["erstes_bild"] + 1
    seen = [(one["codec_type"], one["width"], one["height"], int(one["nb_read_frames"])) for one in found]
    if seen != [("video", expected["breite"], expected["hoehe"], pictures)]:
        raise checks.Bad("the clip has other pictures than ordered")
    target = Path(job["output"])
    target.parent.mkdir(parents=True, exist_ok=True)
    draft = target.with_suffix(".part")
    shutil.copyfile(result / "bilder.mp4", draft)
    draft.replace(target)
    return checks.film(job)


def fail(board: dict, name: str, reason: str) -> None:
    job = board["jobs"][name]
    job.update(state="failed", error=reason)
    boards.tell(board, f"failed {job['order']}", f"⚠️ Robots’ Render „{name}“ ist nicht brauchbar: {reason}")


def settle(board: dict, home: Path, name: str, now: float) -> None:
    job = board["jobs"][name]
    result = home / "results" / job["order"]
    if (result / FAILED).is_file():
        fail(board, name, (result / FAILED).read_text(encoding="utf-8")[:200])
    elif (result / DONE).is_file():
        job["state"] = "rendered"
        try:
            job.update(proof=accept(job, home), state="verified")
        except (checks.Bad, OSError, ValueError) as error:
            fail(board, name, str(error))
    elif job["submitted"] and now > job["submitted"] + 60 * max(LEAST_PATIENCE, 3 * job["minutes"]):
        since = int((now - job["submitted"]) // 60)
        heard = "er hat sich dazu gemeldet" if job["heard"] else "keine Antwort von ihm"
        text = f"⏳ Robots: Für „{name}“ liegt seit {since} Minuten kein Ergebnis vor (erwartet {job['minutes']}), {heard}."
        boards.tell(board, f"late {job['order']}", text)


def step(board: dict, home: Path, now: float) -> None:
    """Settle what came back and prepare the next order, never a second one beside an open one."""
    for name in boards.ordered(board, "station", AT_WORK):
        settle(board, home, name, now)
    ready = boards.ordered(board, "station", ("ready",))
    if ready and not boards.ordered(board, "station", AT_WORK):
        job = board["jobs"][ready[0]]
        try:
            job.update(order=pack(job, ready[0], home, now), state="assigned", submitted=0, heard=0)
        except (boards.Refused, OSError, KeyError) as error:
            job["order"] = f"unpacked-{int(now)}"
            fail(board, ready[0], f"{type(error).__name__}: {error}")
