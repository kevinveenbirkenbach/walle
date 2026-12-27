import base64
import functools
import http.server
import re
import shutil
import struct
import subprocess
import sys
import tempfile
import threading
import time
from pathlib import Path

sys.path.insert(0, str(Path(__file__).parent))

from browser import Browser, PageError

SOURCE, PIECES, COUNT = "/order/quelle", Path("/pieces"), Path(tempfile.gettempdir()) / "count"
LOADED = "document.readyState === 'complete' && typeof window.frame === 'function'"
READY = "Promise.resolve(window.ready).then(() => true)"
PATIENCE = 120
START, PNG = "data:image/png;base64,", b"\x89PNG\r\n\x1a\n"
ENCODER = ("ffmpeg", "-nostdin", "-loglevel", "error")
COLOURS = ("-colorspace", "bt709", "-color_primaries", "bt709", "-color_trc", "bt709")
FILTER = "scale=out_color_matrix=bt709:out_range=tv,format=yuv420p"
ADDED = "format=rgb24,colorchannelmixer=1:1:1:0:1:1:1:0:1:1:1:0,format=gray"
APART = f"blend=all_mode=difference,{ADDED},signalstats,metadata=print:key=lavfi.signalstats.YMAX:file=-"
ROUNDING = 30


class Pages(http.server.SimpleHTTPRequestHandler):
    def log_message(self, *words):
        pass


def serve():
    """Returns:
        The address under which the page finds its own files, in this box only.
    """
    server = http.server.ThreadingHTTPServer(("127.0.0.1", 0), functools.partial(Pages, directory=SOURCE))
    threading.Thread(target=server.serve_forever, daemon=True).start()
    return f"http://127.0.0.1:{server.server_port}/"


def load(browser, address):
    browser.order("Page.navigate", url=address)
    end = time.monotonic() + PATIENCE
    while browser.ask(LOADED) is not True:
        if time.monotonic() > end:
            raise PageError(f"window.frame was not there after {PATIENCE} seconds")
        time.sleep(0.2)
    browser.ask(READY)


def picture(browser, number, size):
    """Args:
        browser: with the page loaded.
        number: of the picture, from 1.
        size: width and height it must have.

    Returns:
        The picture as PNG.
    """
    answer = browser.ask(f"window.frame({number})")
    if not isinstance(answer, str) or not answer.startswith(START):
        raise PageError(f"window.frame({number}) gave no PNG data URL")
    try:
        raw = base64.b64decode(answer[len(START) :], validate=True)
    except ValueError as error:
        raise PageError(f"picture {number} is no base64") from error
    if raw[:8] != PNG or raw[16:24] != struct.pack(">II", *size):
        raise PageError(f"picture {number} is no PNG of {size[0]} x {size[1]}")
    return raw


def gap(one, two):
    """Args:
        one: a picture as PNG.
        two: another PNG of the same size.

    Returns:
        How far the most different point lies apart, red, green and blue added up, 255 at most.
    """
    with tempfile.TemporaryDirectory() as place:
        files = [Path(place) / name for name in ("one.png", "two.png")]
        for file, raw in zip(files, (one, two), strict=True):
            file.write_bytes(raw)
        words = [*ENCODER, "-i", str(files[0]), "-i", str(files[1]), "-filter_complex", APART, "-f", "null", "-"]
        said = subprocess.run(words, capture_output=True, text=True, check=False).stdout
    found = re.findall(r"YMAX=(\d+)$", said, re.MULTILINE)
    if not found:
        raise PageError("two pictures could not be compared")
    return int(found[-1])


def steady(browser, number, size):
    """Args:
        browser: with the page loaded.
        number: of the picture, from 1.
        size: width and height it must have.

    Returns:
        The picture, when a second drawing of it looks the same.
    """
    raw, again = picture(browser, number, size), picture(browser, number, size)
    if raw != again and gap(raw, again) > ROUNDING:
        raise PageError(f"window.frame({number}) gave two different pictures")
    return raw


def render(page, first, last, rate, *size):
    """Args:
        page: the file below the source folder.
        first: number of the first picture.
        last: number of the last picture, included.
        rate: pictures per second.
        size: width and height.
    """
    browser = Browser(*size)
    load(browser, serve() + page)
    words = [
        *ENCODER, "-f", "image2pipe", "-c:v", "png", "-framerate", str(rate), "-i", "pipe:0",
        "-vf", FILTER, "-c:v", "libx264", "-preset", "fast", "-crf", "12", "-bf", "0", *COLOURS,
        "-f", "h264", "pipe:1",
    ]
    with subprocess.Popen(words, stdin=subprocess.PIPE) as encoder:
        for number in range(first, last + 1):
            encoder.stdin.write(steady(browser, number, size))
    browser.close()
    if encoder.returncode:
        raise PageError("the pictures did not become a film")


def join(pictures, rate):
    """Args:
        pictures: how many the whole film must have.
        rate: pictures per second.
    """
    words = [
        *ENCODER, "-progress", str(COUNT), "-f", "h264", "-framerate", str(rate), "-i", "pipe:0", "-c", "copy",
        "-movflags", "frag_keyframe+empty_moov", "-f", "mp4", "pipe:1",
    ]
    with subprocess.Popen(words, stdin=subprocess.PIPE) as encoder:
        for piece in sorted(PIECES.glob("*.h264")):
            with piece.open("rb") as part:
                shutil.copyfileobj(part, encoder.stdin)
    found = int(re.findall(r"^frame=(\d+)$", COUNT.read_text(), re.MULTILINE)[-1])
    if encoder.returncode or found != pictures:
        raise PageError(f"the film has {found} pictures instead of {pictures}")


def main(words):
    kind, *rest = words
    try:
        if kind == "render":
            render(rest[0], *map(int, rest[1:]))
        else:
            join(*map(int, rest))
    except PageError as error:
        print(" ".join(str(error).split())[:400], file=sys.stderr)
        return 3
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
