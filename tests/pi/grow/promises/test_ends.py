import contextlib
import io
import socket
import tarfile
import time
from dataclasses import replace
from unittest import mock

from walle_grow.git import MOST_BYTES, Limit
from walle_guard.box import MOST_ENTRIES, BoxError
from walle_guard.control import ControlError, turn_off

from tests.pi.grow.guard._house import FISH, HouseTest

BLOCK = tarfile.BLOCKSIZE
MINUTE = 60


def header(kind, size):
    """Args:
        kind: type of an entry.
        size: how many bytes it claims to hold.

    Returns:
        The entry without anything behind it.
    """
    one = tarfile.TarInfo("SOUL.md")
    one.type, one.size = kind, size
    return one.tobuf(tarfile.GNU_FORMAT)


def crowd(count):
    """Args:
        count: how many entries.

    Returns:
        An archive with so many empty files.
    """
    page = io.BytesIO()
    with tarfile.open(fileobj=page, mode="w") as box:
        for number in range(count):
            box.addfile(tarfile.TarInfo(f"skills/charter/{number}"))
    return page.getvalue()


def torn_holes():
    """Returns:
        A file with holes whose list of holes goes on behind the end of the archive.
    """
    raw = bytearray(header(tarfile.GNUTYPE_SPARSE, 0))
    raw[482] = 1
    raw[148:156] = b" " * 8
    raw[148:156] = f"{sum(raw):06o}\0 ".encode()
    return bytes(raw)


class Endless:
    def __iter__(self):
        while True:
            time.sleep(0.01)


class Ends(HouseTest):
    def setUp(self):
        super().setUp()
        self.on()

    def one_new(self):
        """Returns:
            The watcher, after something new went live.
        """
        self.town.offer(FISH)
        self.look()
        return self.guard()

    def test_nonsense_in_the_archive_of_his_rules_ends_within_a_second(self):
        kinds = (tarfile.REGTYPE, tarfile.GNUTYPE_LONGNAME, tarfile.XHDTYPE, tarfile.XGLTYPE)
        found = [crowd(MOST_ENTRIES + 1), torn_holes(), *(header(kind, -BLOCK) * 3 for kind in kinds)]
        box = self.guard().world.box
        for number, nonsense in enumerate(found):
            with self.subTest(number), mock.patch.object(box, "hermes", return_value=nonsense):
                began = time.monotonic()
                self.assertRaises(BoxError, box.rules)
                self.assertLess(time.monotonic() - began, 1)

    def test_as_many_files_as_he_may_have_are_read(self):
        box = self.guard().world.box
        with mock.patch.object(box, "hermes", return_value=crowd(MOST_ENTRIES)):
            self.assertEqual(MOST_ENTRIES, len(box.rules()))

    def test_grow_off_ends_when_the_archive_of_his_rules_does_not(self):
        guard, endless = self.one_new(), contextlib.nullcontext(Endless())
        with mock.patch("walle_guard.box.tarfile.open", return_value=endless), mock.patch("walle_guard.box.READING_SECONDS", 0.05):
            self.assertRaises(ControlError, turn_off, guard)
        self.assertEqual((self.town.first, "", []), (self.loaded(), guard.world.box.holds(), self.numbers()))

    def test_grow_off_ends_when_the_internet_swallows_every_question(self):
        guard = self.one_new()
        with socket.create_server(("127.0.0.1", 0), backlog=0) as full, socket.create_connection(full.getsockname()):
            nowhere = replace(guard.world.places, site=f"http://127.0.0.1:{full.getsockname()[1]}")
            began = time.monotonic()
            guard.world = guard.trial.world = replace(guard.world, places=nowhere)
            with mock.patch("walle_guard.trial.SOON", Limit(0.5, MOST_BYTES)):
                turn_off(guard)
            self.assertLess(time.monotonic() - began, MINUTE)
        self.assertEqual((self.town.first, []), (self.loaded(), self.numbers()))
