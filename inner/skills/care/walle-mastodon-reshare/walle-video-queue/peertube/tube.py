import argparse
import importlib
import signal
import sys
import time
from pathlib import Path

import access
import films

sys.path.append(str(Path(__file__).resolve().parents[1] / "scripts"))

boards = importlib.import_module("board")
releases = importlib.import_module("releases")
video_queue = importlib.import_module("video_queue")
SECONDS = 480
AGAIN = "UNFINISHED: run the same command again, it goes on where it stopped"
CONVERTING = "UNFINISHED: PeerTube still converts the film, run the same command again in some minutes"
ON_PEERTUBE = ("uploaded-private", "scheduled", "public")


def upload(home: Path, name: str) -> str:
    """Send a checked film as a private video and note it on the board."""
    with boards.opened(home) as board:
        sheet = releases.sheet(board, name, time.time())
    kept = str(boards.upload_of(home, name))
    with access.signed_in() as ask:
        with boards.held(home, name, sheet["fields"]["name"]):
            films.resume(ask, sheet, kept)
        values = films.upload(ask, sheet, kept, SECONDS)
    if not values:
        return AGAIN
    with boards.opened(home) as board:
        video_queue.uploaded(board, name, values, time.time())
    return f"OK: {name} is uploaded as private: {' '.join(values)}"


def schedule(home: Path, name: str) -> str:
    """Give a private video its date, and note it only when PeerTube took it."""
    with boards.opened(home) as board:
        job = boards.find(board, name)
        video_queue.scheduled(board, name, [job["date"]], time.time())
        with access.signed_in() as ask:
            return f"OK: {name} becomes public at {films.schedule(ask, job['uuid'], job['date'])}"


def publish(home: Path, name: str) -> str:
    """Make an uploaded video public now, in the same order as schedule."""
    with boards.opened(home) as board:
        releases.note_publication(board, name, time.time())
        with access.signed_in() as ask:
            films.publish(ask, board["jobs"][name]["uuid"])
    return f"OK: {name} is public, the next `tick` notes its address"


def replace(home: Path, name: str) -> str:
    """Put a checked film and its papers under the address of a public video."""
    with boards.opened(home) as board:
        job = releases.check_replacement(board, name)
    with access.signed_in() as ask:
        uuid = films.replace(ask, job, str(boards.upload_of(home, name)), SECONDS)
        if not uuid:
            return AGAIN
        films.set_papers(ask, uuid, releases.papers_of(job))
        if not films.is_converted(ask, uuid):
            return CONVERTING
    with boards.opened(home) as board:
        video_queue.replaced(board, name, [job["replaces"]], time.time())
    return f"OK: {job['replaces']} shows the new film"


def papers(home: Path, name: str) -> str:
    """Send description, captions and cover of a job again to its video."""
    with boards.opened(home) as board:
        job = boards.find(board, name)
    lacking = releases.missing_papers(job)
    if job["state"] not in ON_PEERTUBE or lacking:
        raise boards.Refused(f"{name} is {job['state']} and lacks: {lacking}")
    with access.signed_in() as ask:
        films.set_papers(ask, job["uuid"] or job["url"].rsplit("/", 1)[-1], releases.papers_of(job))
    return f"OK: {name} has its description, captions and cover"


COMMANDS = {command.__name__: command for command in (upload, schedule, publish, replace, papers)}
EXPECTED = (boards.Refused, releases.desk.Refused, films.Problem, access.core.LoginError, OSError)


def main(argv: list[str]) -> int:
    parser = argparse.ArgumentParser(prog="tube.py")
    parser.add_argument("command", choices=COMMANDS)
    parser.add_argument("name")
    args = parser.parse_args(argv)
    signal.signal(signal.SIGTERM, lambda *_: sys.exit(1))
    try:
        print(COMMANDS[args.command](boards.HOME, args.name))
    except EXPECTED as error:
        reason = str(error)
    except Exception as error:
        reason = f"unexpected {type(error).__name__}, no detail is printed"
    else:
        return 0
    print(f"FAIL: {reason}. Run `video_queue.py show` and correct the cause. Was the sign-in refused? Tell the operator instead.", file=sys.stderr)
    return 1


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
