import hashlib
import json
import struct
import subprocess
from pathlib import Path

PODCAST = Path("/opt/data/private/podcast")
MOST_DRIFT = 0.5


class Bad(Exception):
    pass


def digest(path: Path) -> str:
    with path.open("rb") as file:
        return hashlib.file_digest(file, "sha256").hexdigest()


def is_whole(path: Path) -> bool:
    """Returns:
        Whether the file is there, holds something and, as a GLB, has its whole length.
    """
    if not path.is_file() or not path.stat().st_size:
        return False
    if path.suffix != ".glb":
        return True
    with path.open("rb") as file:
        head = file.read(12)
    return len(head) == 12 and struct.unpack("<4sII", head) == (b"glTF", 2, path.stat().st_size)


def agent_faults(podcast: Path, agents: list[str]) -> list[str]:
    """Args:
        podcast: folder of the podcast; agenten/identities.json in it holds figure and voice of each agent.
        agents: the agents who are seen and heard.

    Returns:
        What is missing or was changed: each agent keeps one figure and one voice, and no voice is given twice.
    """
    if not agents:
        return []
    known = json.loads((podcast / "agenten/identities.json").read_text(encoding="utf-8"))
    voices = [entry["voice"] for entry in known.values() if entry["voice"]]
    faults = []
    for agent in agents:
        entry = known.get(agent)
        if entry is None:
            faults.append(f"{agent} has no figure and no voice")
            continue
        figure = podcast / entry["avatar"]
        if not is_whole(figure) or digest(figure) != entry["sha256"]:
            faults.append(f"the figure of {agent} is missing or changed")
        if not entry["voice"]:
            faults.append(f"the voice of {agent} is not chosen")
        elif voices.count(entry["voice"]) > 1:
            faults.append(f"the voice of {agent} is given twice")
    return faults


def missing(job: dict, podcast: Path) -> list[str]:
    """Returns:
        Everything that keeps the job from being rendered. Only an empty list lets it start.
    """
    needed = [*job["needs"], *([job["sound"]] if job["sound"] else [])]
    files = [f"file {path}" for path in needed if not is_whole(Path(path))]
    waiting = [entry["text"] for entry in job["gates"] if entry["gate"] == "render" and not entry["evidence"]]
    return files + agent_faults(podcast, job["agents"]) + waiting


def said_by(words: list[str]) -> str:
    done = subprocess.run(words, capture_output=True, text=True, stdin=subprocess.DEVNULL, check=False)
    if done.returncode:
        raise Bad(f"{words[0]}: {done.stderr.strip()[-300:]}")
    return done.stdout


def length(path: Path) -> float:
    return float(said_by(["ffprobe", "-v", "error", "-show_entries", "format=duration", "-of", "csv=p=0", str(path)]))


def streams(path: Path, *more: str) -> list[dict]:
    fields = "stream=codec_type,width,height,avg_frame_rate,nb_read_frames"
    return json.loads(said_by(["ffprobe", "-v", "error", *more, "-show_entries", fields, "-of", "json", str(path)]))["streams"]


def film(job: dict) -> dict:
    """Args:
        job: a job whose output file should be finished.

    Returns:
        The proof: checksum, length and size of the picture.

    Raises:
        Bad: the file cannot be read to its end, lacks picture or sound, or is not as long as its sound.
    """
    path = Path(job["output"])
    if not is_whole(path):
        raise Bad("the output file is missing")
    found = {stream["codec_type"]: stream for stream in streams(path)}
    wanted = {"video", "audio"} if job["kind"] == "film" else {"video"}
    if wanted - found.keys():
        raise Bad(f"no {' and no '.join(sorted(wanted - found.keys()))} in the file")
    seconds = length(path)
    if job["sound"] and abs(seconds - length(Path(job["sound"]))) > MOST_DRIFT:
        raise Bad("the film is not as long as its sound")
    said_by(["ffmpeg", "-nostdin", "-v", "error", "-xerror", "-i", str(path), "-f", "null", "-"])
    video = found["video"]
    return {"sha256": digest(path), "seconds": seconds, "size": f"{video['width']}x{video['height']}"}
