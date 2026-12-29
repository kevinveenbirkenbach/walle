import contextlib
import os
import re
import shutil

from walle_selfcare.config import ConfigError, require

FILE = "boot/firmware/cmdline.txt"
CONTROLLERS = "sys/fs/cgroup/cgroup.controllers"
OPTION = "cgroup_enable=memory"
OURS = re.compile(rf"\s+{OPTION}(?!\S)|(?<!\S){OPTION}\s+")
SWITCH = re.compile(r"(?<!\S)cgroup_(enable|disable)=(?:\S*,)?memory(?:,\S*)?(?!\S)")
WRITTEN = "limits written"
OFF = "off"
WAITS = "The memory limits of my computer do not work yet: they begin with its next restart."
WORKS = "The memory limits of my computer work: no program can take all of its memory."
UNDONE = "The memory limits of my computer were switched off by hand. To switch them on again, run make setup-selfcare."
MISSING = "The memory limits of my computer are off. Next step: run make setup-selfcare."
REFUSED = (
    "The memory limits of my computer do not work, although it started again since they were switched on."
    " Everything else works as before. Next step: run grep cmdline /boot/firmware/config.txt on the Pi"
    " and show the answer to somebody who knows the Pi."
)


def asks(options):
    """Args:
        options: start options in one line.

    Returns:
        True when they switch the memory limits of the kernel on; of several the last one counts.
    """
    words = SWITCH.findall(options)
    return bool(words) and words[-1] == "enable"


def read(root):
    """Args:
        root: / on the Pi, a folder with stand-in files in a test.

    Returns:
        The file with the start options.

    Raises:
        ConfigError: it is missing or its first line is empty.
    """
    path = root / FILE
    try:
        text = path.read_bytes().decode("utf-8")
    except (OSError, UnicodeDecodeError) as error:
        raise ConfigError(f"{path}: {error}") from error
    require(text.partition("\n")[0].strip(), f"{path}: its first line holds no start options")
    return text


def write(root, text):
    """Args:
        root: / or a folder with stand-in files.
        text: the whole new file; it takes the place of the old one in one step.
    """
    path = root / FILE
    fresh = path.with_name("cmdline.new")
    try:
        with fresh.open("wb") as file:
            file.write(text.encode("utf-8"))
            file.flush()
            os.fsync(file.fileno())
        shutil.copymode(path, fresh)
        fresh.replace(path)
    except OSError:
        with contextlib.suppress(OSError):
            fresh.unlink()
        raise
    folder = os.open(path.parent, os.O_RDONLY)
    try:
        os.fsync(folder)
    finally:
        os.close(folder)


def switch_on(root):
    """Args:
        root: / or a folder with stand-in files.

    Returns:
        True when the option was missing and is there now. Every other option stays as it was.
    """
    text = read(root)
    first, line_end, rest = text.partition("\n")
    if asks(first):
        return False
    options = first.rstrip()
    write(root, f"{options} {OPTION}{first[len(options):]}{line_end}{rest}")
    return True


def switch_off(root):
    """Args:
        root: / or a folder with stand-in files.

    Returns:
        True when the option was there and is gone now. Every other option stays as it was.
    """
    text = read(root)
    first, line_end, rest = text.partition("\n")
    without = OURS.sub("", first)
    if without == first:
        return False
    write(root, f"{without}{line_end}{rest}")
    return True


def works(root):
    """Args:
        root: / or a folder with stand-in files.

    Returns:
        True when the kernel that runs now can limit the memory of a program.
    """
    try:
        return "memory" in (root / CONTROLLERS).read_text(encoding="ascii").split()
    except OSError:
        return False


def sentence(root, store, boot):
    """Args:
        root: / or a folder with stand-in files.
        store: the open value file.
        boot: id of the present start.

    Returns:
        Whether the limits work, in one sentence, and the one step that helps when they do not.
    """
    written = store.get(WRITTEN)
    if written == OFF:
        return UNDONE
    if works(root):
        return WORKS
    try:
        wanted = asks(read(root).partition("\n")[0])
    except ConfigError as error:
        return (
            f"The memory limits of my computer do not work, because its start options cannot be read: {error}."
            " Everything else works as before. Next step: show this sentence to somebody who knows the Pi."
        )
    if not wanted:
        return MISSING
    return WAITS if written in (None, boot) else REFUSED
