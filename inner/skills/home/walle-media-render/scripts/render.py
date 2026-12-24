import re
import textwrap
from xml.etree import ElementTree
from xml.sax.saxutils import escape

from failure import Failure
from media_check import SIZE, check_sound, probe, run_tool
from run_folder import (
    PICTURE,
    SOUND,
    VIDEO,
    discard,
    product,
    read_file,
    transcript,
)
from seal import need_sealed, seal, sums

FRAMES = "5"
LINE_LENGTH = 36
LINE_HEIGHT = 1.25
PLACEHOLDER = re.compile(r"\{\{(SCENE|TITLE)\}\}")


def scenes_of(template):
    """Args:
        template: the text of the picture template.

    Returns:
        Names of the scenes the template can show.

    Raises:
        Failure: the template is not valid XML.
    """
    try:
        root = ElementTree.fromstring(template)
    except ElementTree.ParseError as error:
        raise Failure(f"The picture template is broken XML: {error}.") from error
    return {part.get("id") for part in root.iter() if part.get("class") == "scene"}


def title_lines(title):
    """Args:
        title: the title.

    Returns:
        The title as centred lines in escaped SVG.
    """
    lines = textwrap.wrap(title, LINE_LENGTH)
    first = -LINE_HEIGHT * (len(lines) - 1) / 2
    shifts = [first, *[LINE_HEIGHT] * (len(lines) - 1)]
    return "".join(
        f'<tspan x="{SIZE[0] // 2}" dy="{shift}em">{escape(line)}</tspan>'
        for shift, line in zip(shifts, lines, strict=True)
    )


def fill_template(template, scene, title):
    """Args:
        template: the text of the picture template.
        scene: name of the scene to show.
        title: the title to write below the scene.

    Returns:
        The finished picture as SVG.

    Raises:
        Failure: the template lacks a placeholder or the scene.
    """
    missing = {"SCENE", "TITLE"} - set(PLACEHOLDER.findall(template))
    if missing:
        raise Failure(f"The picture template has no {{{{{min(missing)}}}}} in it.")
    scenes = scenes_of(template)
    if scene not in scenes:
        known = " and ".join(sorted(scenes))
        raise Failure(f"The scene {scene!r} is not in the template, it has {known}.")
    values = {"SCENE": escape(scene, {'"': "&quot;"}), "TITLE": title_lines(title)}
    return PLACEHOLDER.sub(lambda hit: values[hit[1]], template)


def draw_picture(run, svg):
    """Args:
        run: the open run.
        svg: the finished picture as SVG.

    Returns:
        Path of the PNG in the scratch folder.

    Raises:
        Failure: ffmpeg cannot draw the picture.
    """
    source = run.scratch / "picture.svg"
    target = run.scratch / "picture.png"
    source.write_text(svg, encoding="utf-8")
    options = ["-nostdin", "-v", "error", "-y"]
    output = ["-frames:v", "1", "-update", "1", "-pix_fmt", "rgb24", str(target)]
    run_tool(["ffmpeg", *options, "-i", str(source), *output])
    return target


def make_video(run, picture, sound, seconds):
    """Args:
        run: the open run.
        picture: path of the PNG.
        sound: path of the sound file.
        seconds: length of the sound.

    Returns:
        Path of the MP4 in the scratch folder.

    Raises:
        Failure: ffmpeg fails, or the text or the sound changed meanwhile.
    """
    target = run.scratch / "video.mp4"
    options = ["-nostdin", "-v", "error", "-y"]
    still = ["-loop", "1", "-framerate", FRAMES, "-i", str(picture)]
    image = ["-c:v", "libx264", "-tune", "stillimage", "-preset", "veryfast"]
    image += ["-pix_fmt", "yuv420p", "-r", FRAMES]
    voice = ["-i", str(sound), "-map", "0:v", "-map", "1:a", "-c:a", "aac"]
    voice += ["-b:a", "96k", "-t", f"{seconds:.3f}"]
    end = ["-map_metadata", "-1", "-movflags", "+faststart", str(target)]
    try:
        run_tool(["ffmpeg", *options, *still, *voice, *image, *end])
        need_sealed(run, [transcript(run), sound])
    except Failure:
        target.unlink(missing_ok=True)
        raise
    return target


def render(run, template, scene, limits):
    """Args:
        run: the open run.
        template: path of the picture template.
        scene: name of the scene to show.
        limits: shortest and longest allowed length of the sound in seconds.

    Returns:
        Path of the finished video.

    Raises:
        Failure: a file is missing, the sound is wrong or ffmpeg fails.
    """
    discard(run, [PICTURE, VIDEO])
    text = transcript(run)
    title = read_file(text).split("\n")[0]
    sound = product(run, SOUND)
    passed = need_sealed(run, [text])
    record = seal(run, {text.name: passed[text.name]} | sums([sound]))
    seconds = check_sound(probe(sound), limits)
    svg = fill_template(read_file(template), scene, title)
    picture = draw_picture(run, svg)
    video = make_video(run, picture, sound, seconds)
    picture = picture.replace(product(run, PICTURE))
    video = video.replace(product(run, VIDEO))
    seal(run, record | sums([picture, video]))
    return video
