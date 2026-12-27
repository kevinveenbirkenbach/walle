import subprocess
import tempfile
from pathlib import Path

NAME = "walle-films"
RECIPE = Path(__file__).resolve().parents[1] / "box"
LOCKED = (
    "--rm",
    "--init",
    f"--name={NAME}",
    "--network=none",
    "--read-only",
    "--tmpfs=/tmp:rw,nosuid,nodev,size=2g,mode=1777",
    "--shm-size=1g",
    "--cap-drop=ALL",
    "--security-opt=no-new-privileges",
    "--user=65534:65534",
    "--pids-limit=400",
    "--memory=6g",
    "--memory-swap=6g",
    "--cpus=4",
    "--cpu-shares=128",
    "--log-driver=none",
    "--pull=never",
)
NO_BOX, TOO_LONG = (125, 126, 127), (124, 137)
BLOCK = 1 << 20


class PageFailed(Exception):
    pass


class LaptopFailed(Exception):
    pass


def is_there():
    """Returns:
        Whether Docker answers and has the box.
    """
    return not subprocess.run(["docker", "image", "inspect", NAME], capture_output=True, check=False).returncode


def build():
    if not is_there() and subprocess.run(["docker", "build", "--tag", NAME, str(RECIPE)], check=False).returncode:
        raise LaptopFailed("the box is missing and could not be built")


def judge(code, said):
    """Args:
        code: the exit code of the box.
        said: its last words.
    """
    if code in NO_BOX or (code and not is_there()):
        raise LaptopFailed(f"the box did not start: {said}")
    if code in TOO_LONG:
        raise PageFailed("ein Stück hat länger als 30 Minuten oder mehr als 6 GB Speicher gebraucht")
    if code:
        raise PageFailed(said)


def run(words, target, most):
    """Args:
        words: for docker run, after the lock.
        target: file that gets what the box writes; it is there only when all went well.
        most: how many bytes it may write.
    """
    build()
    draft = target.with_suffix(".part")
    with tempfile.TemporaryFile() as said, draft.open("wb") as film:
        box = subprocess.Popen(
            ["docker", "run", *LOCKED, *words], stdin=subprocess.DEVNULL, stdout=subprocess.PIPE, stderr=said
        )
        with box:
            size = 0
            while block := box.stdout.read(BLOCK):
                size += len(block)
                if size > most:
                    subprocess.run(["docker", "kill", NAME], capture_output=True, check=False)
                    raise PageFailed(f"der Film ist größer als {most // 10**9} GB")
                film.write(block)
        said.seek(0)
        lines = said.read(4000).decode("utf-8", "replace").split("\n")
    judge(box.returncode, next((line for line in reversed(lines) if line.strip()), ""))
    draft.replace(target)


def render(copy, order, span, target):
    """Args:
        copy: folder of the order on this computer.
        order: its values.
        span: numbers of the first and the last picture of this piece.
        target: file for the piece.
    """
    numbers = map(str, (*span, order.rate, order.width, order.height))
    words = ["--gpus=all", f"--volume={copy}:/order:ro", NAME, "render", order.page, *numbers]
    run(words, target, 2_000_000_000)


def join(pieces, order, target):
    """Args:
        pieces: folder with all pieces.
        order: the values of the order.
        target: file for the whole film.
    """
    words = [f"--volume={pieces}:/pieces:ro", NAME, "join", str(order.pictures), str(order.rate)]
    run(words, target, 10_000_000_000)
