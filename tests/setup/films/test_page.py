import base64
import struct
import unittest
import unittest.mock

import film
from browser import Browser, PageError


def png(width, height):
    head = b"\x89PNG\r\n\x1a\n" + b"\0\0\0\rIHDR" + struct.pack(">II", width, height)
    return "data:image/png;base64," + base64.b64encode(head).decode()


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
