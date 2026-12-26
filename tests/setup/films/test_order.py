import unittest

from walle_films.order import Incomplete, Refused, read, take

from tests.setup.films._cloud import NAME, CloudCase, seal


class TestOrder(CloudCase):
    def taken(self, folder):
        copy = self.work / folder.name
        copy.mkdir()
        take(folder, copy)
        return read(copy)

    def test_a_good_order_is_read(self):
        for page in ("index.html", "quelle/index.html"):
            with self.subTest(page):
                order = self.taken(self.put(f"2026-12-26_{len(page)}", seite=page))
                self.assertEqual((order.page, order.pictures, order.rate), ("index.html", 1200, 24))

    def test_a_wrong_value_is_refused(self):
        wrong = (
            {"seite": "../index.html"},
            {"seite": "/etc/passwd.html"},
            {"seite": "--help.html"},
            {"seite": "fehlt.html"},
            {"seite": None},
            {"erstes_bild": 0},
            {"erstes_bild": "1"},
            {"letztes_bild": 0.5},
            {"letztes_bild": True},
            {"erstes_bild": 9, "letztes_bild": 8},
            {"letztes_bild": 200_000},
            {"bilder_pro_sekunde": 0},
            {"breite": 1281},
            {"hoehe": 4000},
        )
        for place, changes in enumerate(wrong):
            with self.subTest(changes), self.assertRaises(Refused):
                self.taken(self.put(f"2026-12-26_{place}", **changes))

    def test_a_link_never_brings_a_file_of_the_laptop_along(self):
        secret = self.home / "secret"
        secret.write_text("mine", encoding="utf-8")
        for place, target in enumerate((secret, self.home)):
            folder = self.put(f"2026-12-26_{place}")
            (folder / "quelle/more").symlink_to(target)
            seal(folder)
            with self.subTest(target), self.assertRaises(Refused):
                self.taken(folder)

    def test_sums_must_fit_exactly(self):
        def more(folder):
            (folder / "quelle/more.js").write_text("1", encoding="utf-8")

        def changed(folder):
            (folder / "quelle/modelle/figur.glb").write_bytes(b"other")

        def missing(folder):
            (folder / "quelle/modelle/figur.glb").unlink()

        def nonsense(folder):
            (folder / "SHA256SUMS").write_bytes(b"\xff\xfe nonsense\n")

        def none(folder):
            (folder / "SHA256SUMS").unlink()

        for harm in (more, changed, missing, nonsense, none):
            folder = self.put(f"2026-12-26_{harm.__name__}")
            harm(folder)
            with self.subTest(harm.__name__), self.assertRaises(Incomplete):
                self.taken(folder)

    def test_a_paper_that_is_no_paper_is_refused(self):
        for place, text in enumerate(("", "[]", "{", "null", "[" * 200_000, " " * 1_000_001)):
            folder = self.put(f"2026-12-26_{place}")
            (folder / "auftrag.json").write_text(text, encoding="utf-8")
            seal(folder)
            with self.subTest(text[:9]), self.assertRaises(Refused):
                self.taken(folder)

    def test_the_copy_is_what_counts(self):
        folder = self.put(NAME)
        copy = self.work / NAME
        copy.mkdir()
        take(folder, copy)
        (folder / "quelle/index.html").write_text("changed later", encoding="utf-8")
        self.assertEqual(read(copy).pictures, 1200)


if __name__ == "__main__":
    unittest.main()
