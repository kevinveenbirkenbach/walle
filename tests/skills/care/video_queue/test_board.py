import json
import unittest

import board as boards
import checks
import video_queue

from ._support import QueueCase


class BoardTest(QueueCase):
    def test_the_operator_comes_first_then_new_films_then_upgrades(self):
        for name, facts in (("old", {"rank": "upgrade"}), ("new", {}), ("hot", {"topical": True}), ("his", {"rank": "operator"})):
            self.job(name, **facts)
        self.assertEqual(boards.ordered(self.board, "pi", ("ready",)), ["his", "hot", "new", "old"])

    def test_a_job_a_title_and_an_output_exist_only_once(self):
        self.job("a", title="T")
        for name, facts in (("a", {"output": "1"}), ("b", {"output": "2", "title": "T"}), ("c", {"output": str(self.home / "a.mp4")})):
            with self.subTest(name), self.assertRaises(boards.Refused):
                boards.add(self.board, name, facts)

    def test_a_failed_change_is_not_saved(self):
        with boards.opened(self.home) as board:
            boards.add(board, "a", {"output": "1"})
        with self.assertRaises(boards.Refused), boards.opened(self.home) as board:
            board["jobs"].clear()
            raise boards.Refused("stop")
        self.assertIn("a", json.loads((self.home / "queue.json").read_text(encoding="utf-8"))["jobs"])

    def test_a_started_film_keeps_its_parts(self):
        self.job("a", state="running")
        with self.assertRaises(boards.Refused):
            boards.change(self.board, self.home, "a", {"command": ["true"]})
        boards.change(self.board, self.home, "a", {"title": "New"})

    def test_a_name_that_could_not_be_part_of_a_file_name_is_refused(self):
        for name in ("../a", "a b", "Folge", "a_b", ""):
            with self.subTest(name), self.assertRaisesRegex(boards.Refused, "small letters, digits and hyphens"):
                self.job(name)
        self.assertEqual(self.board["jobs"], {})

    def test_an_uploaded_film_keeps_its_title(self):
        for state in ("uploaded-private", "scheduled", "public"):
            job = self.job(state, title=f"Old {state}", state=state)
            with self.subTest(state), self.assertRaises(boards.Refused):
                boards.change(self.board, self.home, state, {"title": "New"})
            self.assertEqual(job["title"], f"Old {state}")
        boards.change(self.board, self.home, "public", {"cards": []})

    def test_a_film_keeps_its_title_while_its_upload_is_half_done(self):
        job = self.job("a", title="Old", state="verified")
        kept = self.home / "uploads/a.json"
        kept.parent.mkdir()
        kept.write_text("{}", encoding="utf-8")
        with self.assertRaisesRegex(boards.Refused, "upload"):
            boards.change(self.board, self.home, "a", {"title": "New", "cards": []})
        self.assertEqual(job["title"], "Old")
        boards.change(self.board, self.home, "a", {"cards": []})
        kept.unlink()
        boards.change(self.board, self.home, "a", {"title": "New"})
        self.assertEqual(job["title"], "New")

    def test_a_gate_needs_evidence_and_cannot_be_overwritten(self):
        job = self.job("a", gates=[{"gate": "public", "text": "yes of the guest"}])
        with self.assertRaises(boards.Refused):
            boards.open_gate(self.board, "a", "yes of the guest", " ")
        with self.assertRaises(boards.Refused):
            boards.change(self.board, self.home, "a", {"gates": []})
        self.assertEqual(boards.closed(job, "public"), ["yes of the guest"])
        boards.open_gate(self.board, "a", "yes of the guest", "letter of today")
        self.assertEqual(boards.closed(job, "public"), [])


    def test_a_curly_apostrophe_opens_a_condition_that_was_kept_with_a_straight_one(self):
        for kept, given in (("the guest's yes", "the guest\u2019s yes"), ("the guest\u2019s yes", "the guest's yes")):
            with self.subTest(kept):
                self.board["jobs"].clear()
                job = self.job("a", gates=[{"gate": "public", "text": kept}])
                for other in ("the guests yes", "the guest\u2019s no", "the guest\u2019s  yes"):
                    with self.assertRaisesRegex(boards.Refused, "no such open condition"):
                        boards.open_gate(self.board, "a", other, "letter of today")
                boards.open_gate(self.board, "a", given, "letter of today")
                self.assertEqual([(gate["text"], gate["evidence"]) for gate in job["gates"]], [(kept, "letter of today")])
                with self.assertRaisesRegex(boards.Refused, "no such open condition"):
                    boards.open_gate(self.board, "a", given, "another letter")


class AssetTest(QueueCase):
    def setUp(self):
        super().setUp()
        (self.home / "agenten").mkdir()
        (self.home / "a.png").write_bytes(b"figure")
        self.known = {"a": {"avatar": "a.png", "sha256": checks.digest(self.home / "a.png"), "voice": "Ann"}}

    def faults(self):
        (self.home / "agenten/identities.json").write_text(json.dumps(self.known), encoding="utf-8")
        return checks.agent_faults(self.home, ["a"])

    def test_an_agent_keeps_figure_and_voice(self):
        self.assertEqual(self.faults(), [])
        self.known["b"] = {"avatar": "b.png", "sha256": "", "voice": "Ann"}
        self.assertEqual(self.faults(), ["the voice of a is given twice"])
        self.known["a"] |= {"voice": None, "sha256": "other"}
        self.assertEqual(self.faults(), ["the figure of a is missing or changed", "the voice of a is not chosen"])

    def test_a_film_waits_for_every_file(self):
        job = self.job("film", needs=[str(self.home / "later.png")], state="needs-assets")
        video_queue.refresh(self.board)
        self.assertEqual(job["state"], "needs-assets")
        (self.home / "later.png").write_bytes(b"x")
        video_queue.refresh(self.board)
        self.assertEqual((job["state"], job["missing"]), ("ready", []))

    def test_a_cut_off_model_is_missing(self):
        path = self.home / "m.glb"
        path.write_bytes(b"glTF\x02\0\0\0\xff\0\0\0")
        self.assertFalse(checks.is_whole(path))


if __name__ == "__main__":
    unittest.main()
