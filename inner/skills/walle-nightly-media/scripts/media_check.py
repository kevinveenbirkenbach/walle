import json
import subprocess

from failure import Failure

SIZE = (1280, 720)
TOLERANCE = 1.0
PATIENCE = 1800


def run_tool(arguments):
    """Args:
        arguments: the command and its arguments.

    Returns:
        What the command wrote to its standard output.

    Raises:
        Failure: the command is not installed, fails or never ends.
    """
    try:
        done = subprocess.run(
            arguments,
            stdin=subprocess.DEVNULL,
            capture_output=True,
            text=True,
            errors="replace",
            check=False,
            timeout=PATIENCE,
        )
    except FileNotFoundError as error:
        raise Failure(f"The program {arguments[0]} is not installed.") from error
    except subprocess.TimeoutExpired as error:
        minutes = PATIENCE // 60
        raise Failure(
            f"The program {arguments[0]} took over {minutes} minutes."
        ) from error
    if done.returncode:
        reason = " ".join(done.stderr.split())[-300:]
        raise Failure(f"The program {arguments[0]} failed: {reason}")
    return done.stdout


def probe(path):
    """Args:
        path: path of a sound or video file.

    Returns:
        Its format and streams as ffprobe describes them.

    Raises:
        Failure: ffprobe cannot read the file.
    """
    options = ["-v", "error", "-show_streams", "-show_format", "-of", "json"]
    return json.loads(run_tool(["ffprobe", *options, str(path)]))


def seconds_of(part):
    """Args:
        part: a format or a stream from probe.

    Returns:
        Its length in seconds.

    Raises:
        Failure: it has no length.
    """
    try:
        return float(part["duration"])
    except (KeyError, ValueError) as error:
        raise Failure("The media file does not tell its length.") from error


def check_sound(found, limits):
    """Args:
        found: result of probe for the sound file.
        limits: shortest and longest allowed length in seconds.

    Returns:
        The length of the sound in seconds.

    Raises:
        Failure: the sound has the wrong format or length.
    """
    streams = found["streams"]
    formats = [
        (part.get("codec_name"), part.get("channels"), part.get("sample_rate"))
        for part in streams
    ]
    if found["format"]["format_name"] != "ogg" or formats != [("opus", 1, "48000")]:
        raise Failure("The sound is not one mono Opus track with 48 kHz in an OGG.")
    seconds = seconds_of(found["format"])
    if not limits[0] <= seconds <= limits[1]:
        raise Failure(
            f"The sound is {seconds:.1f} seconds long "
            f"instead of {limits[0]:g} to {limits[1]:g}."
        )
    return seconds


def check_video(found, sound_seconds):
    """Args:
        found: result of probe for the video file.
        sound_seconds: length of the sound file in seconds.

    Returns:
        The length of the video in seconds.

    Raises:
        Failure: the video has the wrong format or length.
    """
    streams = {part.get("codec_name"): part for part in found["streams"]}
    if "mp4" not in found["format"]["format_name"].split(","):
        raise Failure("The video is not an MP4 file.")
    if len(found["streams"]) != 2 or set(streams) != {"h264", "aac"}:
        raise Failure("The video is not one H.264 picture track and one AAC track.")
    if (streams["h264"]["width"], streams["h264"]["height"]) != SIZE:
        raise Failure(f"The video is not {SIZE[0]}x{SIZE[1]} in size.")
    for part in (found["format"], *found["streams"]):
        if abs(seconds_of(part) - sound_seconds) > TOLERANCE:
            raise Failure(
                f"The video is {seconds_of(part):.1f} seconds long, "
                f"but the sound is {sound_seconds:.1f}."
            )
    return seconds_of(found["format"])
