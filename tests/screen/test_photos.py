from __future__ import annotations

import os
import tempfile
import unittest
from datetime import UTC, datetime
from pathlib import Path

from scripts.screen.kiosk import photos

HEAD = b"\xff\xd8\xff\xe1\x00\x40Exif\x00\x00"


class Pictures(unittest.TestCase):
    def setUp(self) -> None:
        scratch = tempfile.TemporaryDirectory()
        self.addCleanup(scratch.cleanup)
        self.folder = Path(scratch.name)

    def picture(self, name: str, body: bytes, day: str) -> Path:
        path = self.folder / name
        path.write_bytes(body)
        stamp = datetime.strptime(day, "%Y-%m-%d").replace(tzinfo=UTC, hour=12).timestamp()
        os.utime(path, (stamp, stamp))
        return path

    def test_day_comes_from_the_stamp_inside_the_picture(self) -> None:
        path = self.picture("a.jpg", HEAD + b"2019:07:14 16:20:05\x00pixels", "2024-01-01")
        self.assertEqual(photos.taken(path), "2019-07-14")

    def test_earliest_stamp_wins(self) -> None:
        path = self.picture("a.jpg", HEAD + b"2023:03:02 08:00:00\x00 2021:12:31 23:59:59\x00", "2024-01-01")
        self.assertEqual(photos.taken(path), "2021-12-31")

    def test_day_of_the_file_stands_in_when_no_stamp_is_inside(self) -> None:
        path = self.picture("a.png", b"\x89PNG no stamp here", "2022-05-06")
        self.assertEqual(photos.taken(path), "2022-05-06")

    def test_impossible_stamp_is_ignored(self) -> None:
        path = self.picture("a.jpg", HEAD + b"2023:13:45 08:00:00 0000:00:00 00:00:00", "2022-05-06")
        self.assertEqual(photos.taken(path), "2022-05-06")

    def test_listing_is_sorted_by_day_then_name(self) -> None:
        self.picture("zebra.jpg", HEAD + b"2018:01:01 10:00:00", "2024-01-01")
        self.picture("b.webp", b"x", "2020-02-02")
        self.picture("a.PNG", b"x", "2020-02-02")
        self.assertEqual(
            photos.listing(self.folder),
            [{"name": "zebra.jpg", "date": "2018-01-01"}, {"name": "a.PNG", "date": "2020-02-02"}, {"name": "b.webp", "date": "2020-02-02"}],
        )

    def test_listing_skips_what_is_no_picture(self) -> None:
        self.picture("notes.txt", b"x", "2020-02-02")
        self.picture(".hidden.jpg", b"x", "2020-02-02")
        self.picture("film.mp4", b"x", "2020-02-02")
        (self.folder / "album.jpg").mkdir()
        self.assertEqual(photos.listing(self.folder), [])

    def test_missing_folder_is_an_error(self) -> None:
        with self.assertRaises(OSError):
            photos.listing(self.folder / "nowhere")


if __name__ == "__main__":
    unittest.main()
