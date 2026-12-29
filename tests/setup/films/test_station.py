import json
import os
import re
import shutil
import tempfile
import unittest
import unittest.mock
from pathlib import Path

from walle_films import box, laptop
from walle_films.station import MOST, Station

from tests.setup.films._cloud import NAME, CloudCase, seal

FREE = ""
STAND_IN = Path(__file__).with_name("programs") / "computer.sh"
TIMER = Path(box.__file__).resolve().parents[1] / "units/look.timer"


class TestStation(CloudCase):
    def setUp(self):
        super().setUp()
        self.reasons, self.rendered = iter(()), []
        self.station = Station(self.cloud, self.work, lambda: next(self.reasons, FREE))
        for name, stand_in in (("render", self.render), ("join", self.join)):
            patch = unittest.mock.patch.object(box, name, side_effect=stand_in)
            patch.start()
            self.addCleanup(patch.stop)

    def render(self, _copy, _order, span, target):
        self.rendered.append(span)
        target.write_text(f"{span[0]}-{span[1]} ", encoding="utf-8")

    def join(self, pieces, _order, target):
        target.write_text("".join(each.read_text("utf-8") for each in sorted(pieces.iterdir())), encoding="utf-8")

    def answer(self, name):
        return self.cloud / "ergebnisse" / name

    def test_an_order_becomes_a_film_with_all_its_pictures(self):
        self.put(NAME)
        self.station.turn()
        self.assertEqual(self.rendered, [(1, 500), (501, 1000), (1001, 1200)])
        self.assertEqual((self.answer(NAME) / "bilder.mp4").read_text("utf-8"), "1-500 501-1000 1001-1200 ")
        self.assertEqual(json.loads((self.answer(NAME) / "protokoll.json").read_text("utf-8"))["bilder"], 1200)
        self.assertTrue((self.answer(NAME) / "FERTIG").is_file())
        self.assertFalse((self.work / NAME).exists())

    def test_it_goes_on_where_it_stopped(self):
        self.put(NAME)
        self.reasons = iter((FREE, FREE, "hot"))
        self.station.turn()
        self.assertFalse(self.answer(NAME).exists())
        self.station.turn()
        self.assertEqual(self.rendered, [(1, 500), (501, 1000), (1001, 1200)])
        self.assertTrue((self.answer(NAME) / "FERTIG").is_file())

    def test_nothing_is_made_twice_or_before_it_is_finished(self):
        self.put(NAME)
        (self.put("2026-12-27_later") / "FERTIG").unlink()
        self.station.turn()
        done = len(self.rendered)
        self.station.turn()
        self.assertEqual(len(self.rendered), done)
        self.assertFalse(self.answer("2026-12-27_later").exists())

    def test_a_bad_order_gets_one_sentence_and_the_next_one_its_film(self):
        self.put(NAME, breite=7)
        self.put("2026-12-27_good")
        self.station.turn()
        self.assertIn("breite", (self.answer(NAME) / "FEHLER.txt").read_text("utf-8"))
        self.assertTrue((self.answer("2026-12-27_good") / "FERTIG").is_file())
        self.assertEqual(self.rendered, [(1, 500), (501, 1000), (1001, 1200)])

    def test_a_page_that_fails_is_given_up_after_its_last_try(self):
        self.put(NAME)
        box.render.side_effect = box.PageFailed("window.frame(1) gave no PNG data URL")
        for turn in range(1, MOST["tries"] + 1):
            self.station.turn()
            self.assertEqual((self.answer(NAME) / "FEHLER.txt").exists(), turn == MOST["tries"])
        self.station.turn()
        self.assertEqual(box.render.call_count, MOST["tries"])

    def test_a_film_with_too_few_pictures_is_never_handed_over(self):
        self.put(NAME)
        box.join.side_effect = box.PageFailed("the film has 1199 pictures instead of 1200")
        for _ in range(MOST["tries"]):
            self.station.turn()
        self.assertEqual({file.name for file in self.answer(NAME).iterdir()}, {"FEHLER.txt"})

    def test_an_order_the_cloud_still_copies_gets_time(self):
        folder = self.put(NAME)
        late = folder / "quelle/index.html"
        text = late.read_text("utf-8")
        late.unlink()
        self.station.turn()
        self.assertFalse(self.answer(NAME).exists())
        late.write_text(text, encoding="utf-8")
        self.station.turn()
        self.assertTrue((self.answer(NAME) / "FERTIG").is_file())

    def test_an_order_that_never_gets_complete_is_given_up_after_three_hours(self):
        (self.put(NAME) / "quelle/index.html").unlink()
        pause, end = int(re.search(r"^OnCalendar=\*:0/(\d+)$", TIMER.read_text("utf-8"), re.MULTILINE)[1]), 3 * 60
        for minute in range(pause, end + 1, pause):
            self.station.turn()
            self.assertEqual((self.answer(NAME) / "FEHLER.txt").exists(), minute == end)

    def test_looks_are_not_counted_as_tries(self):
        page = self.put(NAME) / "quelle/index.html"
        text = page.read_text("utf-8")
        page.unlink()
        for _ in range(MOST["tries"]):
            self.station.turn()
        page.write_text(text, encoding="utf-8")
        box.render.side_effect = box.PageFailed("once")
        self.station.turn()
        self.assertFalse(self.answer(NAME).exists())

    def test_no_order_keeps_the_next_one_from_its_film(self):
        for name in (NAME, "2026-12-26_wrong-place", "2026-12-27_good"):
            self.put(name)
        (self.answer("2026-12-26_wrong-place") / "bilder.mp4").mkdir(parents=True)
        good = self.render
        box.render.side_effect = lambda copy, *rest: self.fail_first(copy, good, *rest)
        self.station.turn()
        self.assertTrue((self.answer("2026-12-27_good") / "FERTIG").is_file())

    def fail_first(self, copy, good, *rest):
        if copy.parent.name == NAME:
            raise box.PageFailed("x")
        good(copy, *rest)

    def test_a_changed_order_starts_from_the_beginning(self):
        folder = self.put(NAME)
        self.reasons = iter((FREE, FREE, "hot"))
        self.station.turn()
        (folder / "quelle/index.html").write_text("new", encoding="utf-8")
        seal(folder)
        self.station.turn()
        self.assertEqual(self.rendered.count((1, 500)), 2)

    def test_a_fault_of_the_laptop_is_never_blamed_on_the_order(self):
        self.put(NAME)
        box.render.side_effect = box.LaptopFailed("no docker")
        for _ in range(MOST["tries"] + 1):
            with self.assertRaises(box.LaptopFailed):
                self.station.turn()
        self.assertFalse(self.answer(NAME).exists())

    def test_a_link_among_the_results_leads_nowhere(self):
        self.put(NAME)
        elsewhere = self.home / "elsewhere"
        elsewhere.mkdir()
        self.answer(NAME).symlink_to(elsewhere)
        self.station.turn()
        self.assertEqual(list(elsewhere.iterdir()), [])

    def test_a_linked_file_among_the_results_is_not_written(self):
        self.put(NAME)
        own = self.home / "own.txt"
        own.write_text("mine", encoding="utf-8")
        self.answer(NAME).mkdir(parents=True)
        (self.answer(NAME) / "bilder.mp4").symlink_to(own)
        self.station.turn()
        self.assertEqual(own.read_text("utf-8"), "mine")
        self.assertFalse((self.answer(NAME) / "FERTIG").exists())

    def test_a_file_name_nobody_can_read_is_named_and_the_next_order_goes_on(self):
        (self.put(NAME) / "quelle/\udcff").symlink_to("nowhere")
        self.put("2026-12-27_good")
        self.station.turn()
        self.assertIn("udcff", (self.answer(NAME) / "FEHLER.txt").read_text("utf-8"))
        self.assertTrue((self.answer("2026-12-27_good") / "FERTIG").is_file())


class TestJudge(unittest.TestCase):
    def setUp(self):
        docker = unittest.mock.patch.object(box, "is_there", return_value=True)
        self.docker = docker.start()
        self.addCleanup(docker.stop)

    def test_without_docker_no_order_is_to_blame(self):
        self.docker.return_value = False
        for code in (1, 3, 125, 137):
            with self.subTest(code), self.assertRaises(box.LaptopFailed):
                box.judge(code, "words")

    def test_who_is_to_blame(self):
        self.assertIsNone(box.judge(0, ""))
        for code, blamed in ((3, box.PageFailed), (1, box.PageFailed), (124, box.PageFailed), (137, box.PageFailed), (125, box.LaptopFailed)):
            with self.subTest(code), self.assertRaises(blamed):
                box.judge(code, "words")


class TestBox(unittest.TestCase):
    def test_a_box_that_a_clean_up_removed_is_built_before_the_next_run(self):
        with tempfile.TemporaryDirectory() as folder:
            place = Path(folder)
            shutil.copy(STAND_IN, place / "docker")
            (place / "docker").chmod(0o755)
            search = f"{place}{os.pathsep}{os.environ['PATH']}"
            with unittest.mock.patch.dict(os.environ, {"PATH": search, "CALLS": str(place / "calls"), "HAS_GPU": "yes", "BUILT": "sha256:only"}):
                box.run(["x"], place / "film.bin", 10)
                box.run(["x"], place / "film.bin", 10)
            calls = [line.split() for line in (place / "calls").read_text(encoding="utf-8").splitlines()]
        self.assertEqual([words[1] for words in calls], ["image", "build", "run", "image", "run"])
        self.assertEqual(calls[1][-1], str(Path(box.__file__).resolve().parents[1] / "box"))


class TestLaptop(unittest.TestCase):
    def test_the_memory(self):
        self.assertEqual(laptop.memory("MemTotal:       1000 kB\nMemAvailable:    299 kB\nHugePages:  0\n"), 29)

    def test_a_short_peak_does_not_make_the_processor_hot(self):
        with tempfile.TemporaryDirectory() as place:
            zones = [Path(place) / f"thermal_zone{number}" for number in (0, 1)]
            for zone, kind in zip(zones, ("acpitz", "x86_pkg_temp"), strict=True):
                zone.mkdir()
                (zone / "type").write_text(kind + "\n", encoding="utf-8")
                (zone / "temp").write_text("99000\n", encoding="utf-8")
            later = iter((71000, 97000, 72000, 70000, 70000))
            with unittest.mock.patch.object(laptop.time, "sleep", lambda _: (zones[1] / "temp").write_text(f"{next(later)}\n", encoding="utf-8")):
                self.assertEqual(laptop.heat(Path(place)), 72)

    def test_the_graphics_card(self):
        for text, free in (("5, 15000\n", True), ("31, 15000\n", False), ("0, 1999\n", False)):
            with self.subTest(text):
                self.assertEqual(laptop.graphics(text) == "", free)


if __name__ == "__main__":
    unittest.main()
