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
