from __future__ import annotations

import fcntl
import os
import signal
import stat
import struct
from collections.abc import Callable, Iterator
from dataclasses import dataclass
from pathlib import Path

from scripts.voice.state import Mute

GRACE_SECONDS = 1.0
LOOK_SECONDS = 1.0
OPEN_TO_AUDIO = 0o660
SOUND_OR_VIDEO = ("01", "0e")
QUERYCAP = 0x80685600
ANSWER = struct.Struct("16s32s32sIII12x")
TAKES_PICTURES, CHANGES_PICTURES = 0x1 | 0x1000, 0x4000 | 0x8000


@dataclass(frozen=True)
class Kernel:
    dev: Path
    proc: Path
    sys: Path


def _takes_pictures(node: Path) -> bool:
    answer = bytearray(ANSWER.size)
    try:
        handle = os.open(node, os.O_RDWR | os.O_NONBLOCK | os.O_CLOEXEC)
        try:
            fcntl.ioctl(handle, QUERYCAP, answer)
        finally:
            os.close(handle)
    except OSError:
        return True
    can = ANSWER.unpack(answer)[5]
    return bool(can & TAKES_PICTURES) and not can & CHANGES_PICTURES


def _number(node: Path) -> int:
    try:
        found = node.stat()
    except OSError:
        return 0
    return found.st_rdev if stat.S_ISCHR(found.st_mode) else 0


class Guard:
    def __init__(self, mute: Mute, kernel: Kernel, clock: Callable[[], float], log: Callable[[str], None]) -> None:
        """Args:
            mute: the mute file and the state file.
            kernel: where the devices and the programs are listed.
            clock: answers seconds that never jump back.
            log: takes one line for the journal.
        """
        self.mute = mute
        self.kernel = kernel
        self.clock = clock
        self.log = log
        self.modes: dict[Path, int] = {}
        self.told = ""
        self.closed = True
        self.since: float | None = None
        self.looked = 0.0
        self.cameras: dict[tuple[Path, int, int], bool] = {}

    def step(self) -> None:
        if not self.mute.bars():
            if self.closed:
                self._free()
            return
        self.closed = True
        self.since = self.clock() if self.since is None else self.since
        nodes = list(self._nodes())
        for node in nodes:
            self._bar(node)
        if self.clock() - self.since >= GRACE_SECONDS and (any(self._owners()) or self.clock() - self.looked >= LOOK_SECONDS):
            self.looked = self.clock()
            self._end({number for number in map(_number, nodes) if number})

    def _nodes(self) -> Iterator[Path]:
        yield from self.kernel.dev.glob("snd/pcmC*D*c")
        for node in self.kernel.dev.glob("video*"):
            if self._is_camera(node):
                yield node
        for kind in self.kernel.sys.glob("bus/usb/devices/*:*/bInterfaceClass"):
            try:
                if kind.read_text().strip() not in SOUND_OR_VIDEO:
                    continue
                device = kind.parent.parent / kind.parent.name.partition(":")[0]
                numbers = [int((device / name).read_text()) for name in ("busnum", "devnum")]
            except (OSError, ValueError):
                continue
            yield self.kernel.dev / "bus/usb" / "/".join(f"{number:03d}" for number in numbers)

    def _is_camera(self, node: Path) -> bool:
        try:
            known = (node, _number(node), node.stat().st_ino)
        except OSError:
            return False
        if known not in self.cameras:
            self.cameras[known] = _takes_pictures(node)
        return self.cameras[known]

    def _bar(self, node: Path) -> None:
        try:
            mode = stat.S_IMODE(node.stat().st_mode)
            if mode:
                self.modes[node] = mode
                node.chmod(0)
        except FileNotFoundError:
            return
        except OSError as error:
            self._tell(f"{node} cannot be closed for other programs: {error.strerror}")

    def _free(self) -> None:
        self.closed = False
        self.since = None
        for node in list(self._nodes()):
            try:
                if not stat.S_IMODE(node.stat().st_mode):
                    node.chmod(self.modes[node] if node in self.modes else OPEN_TO_AUDIO)
            except FileNotFoundError:
                continue
            except OSError as error:
                self._tell(f"{node} cannot be opened again: {error.strerror}")
        self.modes.clear()
        self.cameras.clear()
        self.told = ""

    def _tell(self, words: str) -> None:
        if words != self.told:
            self.log(words)
        self.told = words

    def _owners(self) -> Iterator[int]:
        for status in self.kernel.proc.glob("asound/card*/pcm*c/sub*/status"):
            try:
                lines = status.read_text(errors="replace").splitlines()
            except OSError:
                continue
            pairs = [line.partition(":") for line in lines]
            yield from (int(number) for name, _, number in pairs if name.strip() == "owner_pid" and number.strip().isdigit())

    def _end(self, numbers: set[int]) -> None:
        for process in {*self._owners(), *self._holders(numbers)} - {os.getpid()}:
            try:
                name = (self.kernel.proc / str(process) / "comm").read_text(errors="replace").strip()
                os.kill(process, signal.SIGKILL)
            except OSError:
                continue
            self.log(f"ended {name!r} ({process}), because it still recorded while nobody may")

    def _holders(self, numbers: set[int]) -> Iterator[int]:
        for folder in self.kernel.proc.glob("[0-9]*/fd"):
            try:
                handles = list(folder.iterdir())
            except OSError:
                continue
            if any(_number(handle) in numbers for handle in handles):
                yield int(folder.parent.name)
