import base64
import contextlib
import io
import os
import shutil
import struct
import tempfile
import unittest
import unittest.mock
import zlib
from pathlib import Path

import film
from browser import Browser, PageError

ENCODER = Path(__file__).with_name("programs") / "encoder.sh"
GREY = (100, 100, 100)


def png(width, height):
    head = b"\x89PNG\r\n\x1a\n" + b"\0\0\0\rIHDR" + struct.pack(">II", width, height)
    return "data:image/png;base64," + base64.b64encode(head).decode()


def drawing(*point):
    """Args:
        point: red, green and blue of the last point; all others are grey.

    Returns:
        A whole PNG of 16 x 9 as a data URL.
    """
    def part(kind, data):
        return struct.pack(">I", len(data)) + kind + data + struct.pack(">I", zlib.crc32(kind + data))

    points = [bytes((*GREY, 255))] * 143 + [bytes((*point, 255))]
    rows = b"".join(b"\0" + b"".join(points[start : start + 16]) for start in range(0, 144, 16))
    head = struct.pack(">IIBBBBB", 16, 9, 8, 6, 0, 0, 0)
    whole = film.PNG + part(b"IHDR", head) + part(b"IDAT", zlib.compress(rows)) + part(b"IEND", b"")
    return film.START + base64.b64encode(whole).decode()


class TestPicture(unittest.TestCase):
    def test_only_a_png_of_the_ordered_size_gets_into_the_film(self):
        page = unittest.mock.Mock()
        page.ask.return_value = png(1280, 720)
        self.assertTrue(film.picture(page, 1, (1280, 720)).startswith(film.PNG))
        for answer in (png(720, 1280), "data:image/jpeg;base64,AAAA", "data:image/png;base64,AAAA", "data:image/png;base64,!!!!", "data:image/png;base64,iVBORw0KGgo=", None, 7):
            page.ask.return_value = answer
            with self.subTest(answer), self.assertRaises(PageError):
                film.picture(page, 1, (1280, 720))

    def test_a_part_that_is_missing_in_one_of_two_drawings_stops_the_film_but_rounding_does_not(self):
        page = unittest.mock.Mock()
        first, second = png(1280, 720), png(1280, 720) + "AAAA"
        for drawings, apart, good in (([first, first], 255, True), ([first, second], 2, True), ([first, second], 90, False), ([second, first], 90, False)):
            page.ask.side_effect = drawings
            with self.subTest(drawings=drawings, apart=apart), unittest.mock.patch.object(film, "gap", return_value=apart):
                if good:
                    self.assertTrue(film.steady(page, 1, (1280, 720)).startswith(film.PNG))
                else:
                    self.assertRaises(PageError, film.steady, page, 1, (1280, 720))


class TestGap(unittest.TestCase):
    def test_a_comparison_without_a_number_is_no_yes(self):
        for said, apart in (("frame:0 pts:0\nlavfi.signalstats.YMAX=142\n", 142), ("lavfi.signalstats.YMAX=0\n", 0)):
            with self.subTest(said), unittest.mock.patch.object(film.subprocess, "run") as run:
                run.return_value.stdout = said
                self.assertEqual(film.gap(b"one", b"two"), apart)
        with unittest.mock.patch.object(film.subprocess, "run") as run, self.assertRaises(PageError):
            run.return_value.stdout = ""
            film.gap(b"one", b"two")


@unittest.skipUnless(shutil.which("ffmpeg"), "ffmpeg is not installed")
class TestTwoRealPictures(unittest.TestCase):
    def test_one_point_stops_the_film_just_above_the_limit_and_not_at_it(self):
        third, page = film.ROUNDING // 3, unittest.mock.Mock()
        red, green, blue = GREY
        still = ((red + third, green - third, blue + third), (red, green, blue - 3 * third))
        above = ((red + third, green - third, blue + third + 1), (red - 3 * third - 1, green, blue))
        for point in still:
            with self.subTest(still=point):
                page.ask.side_effect = [drawing(*GREY), drawing(*point)]
                self.assertTrue(film.steady(page, 1, (16, 9)).startswith(film.PNG))
        for point in above:
            with self.subTest(above=point), self.assertRaisesRegex(PageError, "two different pictures"):
                page.ask.side_effect = [drawing(*GREY), drawing(*point)]
                film.steady(page, 1, (16, 9))


class TestJoin(unittest.TestCase):
    def join(self, pictures, pieces):
        """Args:
            pictures: how many were ordered.
            pieces: how many pictures each piece holds.

        Returns:
            The exit code of the program in the box, and the film it gave.
        """
        with tempfile.TemporaryDirectory() as folder:
            place = Path(folder)
            shutil.copy(ENCODER, place / "ffmpeg")
            (place / "ffmpeg").chmod(0o755)
            (place / "pieces").mkdir()
            for number, amount in enumerate(pieces):
                (place / f"pieces/{number:07}.h264").write_text(f"{number}\n" * amount, encoding="utf-8")
            with (place / "film").open("wb") as out, contextlib.redirect_stderr(io.StringIO()), \
                 unittest.mock.patch.dict(os.environ, {"PATH": f"{place}{os.pathsep}{os.environ['PATH']}"}), \
                 unittest.mock.patch.multiple(film, PIECES=place / "pieces", COUNT=place / "count"):
                own = os.dup(1)
                os.dup2(out.fileno(), 1)
                try:
                    code = film.main(["join", str(pictures), "24"])
                finally:
                    os.dup2(own, 1)
                    os.close(own)
            return code, (place / "film").read_text(encoding="utf-8")

    def test_the_pieces_become_one_film_in_their_order(self):
        self.assertEqual(self.join(5, [2, 2, 1]), (0, "0\n0\n1\n1\n2\n"))

    def test_a_film_with_another_number_of_pictures_is_a_failure(self):
        for pieces in ([2, 2], [2, 2, 2]):
            with self.subTest(pieces):
                self.assertEqual(self.join(5, pieces)[0], 3)


class TestAsk(unittest.TestCase):
    def test_whatever_a_page_throws_becomes_a_sentence(self):
        page = Browser.__new__(Browser)
        for thrown in ({"value": "x"}, {"description": "x"}, {"value": None}, None):
            details = {"text": "Uncaught"} | ({"exception": thrown} if thrown else {})
            page.order = unittest.mock.Mock(return_value={"result": {}, "exceptionDetails": details})
            with self.subTest(thrown), self.assertRaises(PageError):
                page.ask("window.frame(1)")


if __name__ == "__main__":
    unittest.main()
