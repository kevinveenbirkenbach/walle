import json
import sqlite3
import unittest
from contextlib import closing
from pathlib import Path
from unittest.mock import patch

import board as boards
import checks
import letters
import station
import steps

from ._support import NOW, PROOF, QueueCase

PICTURE = {"seite": "index.html", "erstes_bild": 1, "letztes_bild": 10, "bilder_pro_sekunde": 25, "breite": 1280, "hoehe": 720}


class StationTest(QueueCase):
    def setUp(self):
        super().setUp()
        self.page = self.home / "page"
        self.page.mkdir()
        (self.page / "index.html").write_text("<p>", encoding="utf-8")

    def order(self, name, **facts):
        return self.job(name, place="station", kind="piece", source=str(self.page), picture=PICTURE, minutes=5, **facts)

    def answer(self, job, **changes):
        folder = self.home / "results" / job["order"]
        folder.mkdir(parents=True, exist_ok=True)
        sums = checks.digest(self.home / "orders" / job["order"] / station.SUMS)
        receipt = {**PICTURE, "auftrag": job["order"], "auftrag_sha256sums": sums, **changes}
        (folder / "protokoll.json").write_text(json.dumps(receipt), encoding="utf-8")
        (folder / "bilder.mp4").write_bytes(b"clip")
        lines = [f"{checks.digest(folder / name)}  {name}\n" for name in ("bilder.mp4", "protokoll.json")]
        (folder / station.SUMS).write_text("".join(lines), encoding="utf-8")
        (folder / station.DONE).touch()

    def step(self, minutes, pictures):
        found = [{"codec_type": "video", "width": 1280, "height": 720, "nb_read_frames": str(pictures)}]
        with patch.object(checks, "streams", return_value=found), patch.object(checks, "film", return_value=PROOF):
            station.step(self.board, self.home, NOW + minutes * 60)

    def test_one_order_at_a_time_and_the_mark_is_not_set(self):
        first, second = self.order("a"), self.order("b")
        self.step(0, 10)
        self.step(1, 10)
        self.assertEqual((first["state"], second["state"]), ("assigned", "ready"))
        folder = self.home / "orders" / first["order"]
        self.assertEqual({path.name for path in folder.iterdir()}, {"auftrag.json", "quelle", station.SUMS})

    def test_a_good_result_frees_the_place(self):
        first, second = self.order("a"), self.order("b")
        self.step(0, 10)
        self.answer(first)
        self.step(1, 10)
        self.assertEqual((first["state"], second["state"]), ("verified", "assigned"))
        self.assertEqual(Path(first["output"]).read_bytes(), b"clip")

    def test_a_foreign_or_short_result_is_refused(self):
        for name, changes, pictures in (("foreign", {"auftrag": "other"}, 10), ("short", {}, 9)):
            with self.subTest(name):
                self.board["jobs"].clear()
                job = self.order(name)
                self.step(0, 10)
                self.answer(job, **changes)
                self.step(1, pictures)
                self.assertEqual(job["state"], "failed")

    def test_a_missing_page_fails_and_does_not_stop_the_queue(self):
        job = self.order("a")
        (self.page / "index.html").unlink()
        self.step(0, 10)
        self.assertEqual(job["state"], "failed")

    def test_silence_is_told_once_and_only_after_the_order_was_sent(self):
        job = self.order("a")
        self.step(0, 10)
        self.step(150, 10)
        self.assertEqual(self.board["lines"], [])
        job["submitted"] = NOW
        for minutes in (59, 61, 90):
            self.step(minutes, 10)
        self.assertEqual(len(self.board["lines"]), 1)
        self.assertIn("keine Antwort", self.board["lines"][0])

    def test_the_result_is_fetched_when_it_is_expected_or_announced(self):
        job = self.order("a", state="assigned", order="o")
        self.assertIn("SEND a", steps.wanted(self.board, NOW)[0])
        job["submitted"] = NOW
        self.assertEqual(steps.wanted(self.board, NOW + 60), [])
        self.assertIn("FETCH a", steps.wanted(self.board, NOW + 301)[0])
        job["heard"] = 7
        self.assertIn("FETCH a", steps.wanted(self.board, NOW + 60)[0])


class LetterTest(QueueCase):
    def write(self, text, topic):
        return letters.write(self.board, self.home, letters.Letter(topic, 24, text), NOW)

    def test_a_letter_is_written_once_and_holds_no_secret(self):
        name = self.write("Frage\n\nHallo", "stimmen")
        self.assertEqual(name, "2026-12-26_stimmen.md")
        for text, topic in (("Neu", "stimmen"), ("a@example.org", "mail"), ("Passwort: x", "wort"), ("Hallo", "../x")):
            with self.subTest(topic), self.assertRaises(boards.Refused):
                self.write(text, topic)

    def test_only_a_later_message_of_robots_counts(self):
        path = self.home / "state.db"
        with closing(sqlite3.connect(path)) as database:
            database.executescript(Path(__file__).with_name("answers.sql").read_text(encoding="utf-8"))
        with patch.object(letters, "DATABASE", path.as_uri()):
            self.assertEqual(letters.answer("stimmen", 100), 4)
            self.assertEqual(letters.answer("unbekannt", 100), 0)

    def test_a_missing_answer_is_told_once(self):
        self.board["letters"][self.write("Frage", "stimmen")]["delivered"] = NOW
        with patch.object(letters, "answer", return_value=0):
            for hours in (23, 25, 30):
                letters.step(self.board, NOW + hours * 3600)
        self.assertEqual(len(self.board["lines"]), 1)


if __name__ == "__main__":
    unittest.main()
