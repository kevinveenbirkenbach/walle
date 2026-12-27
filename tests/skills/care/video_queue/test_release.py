import fcntl
import json
import unittest
import urllib.error
from datetime import datetime
from unittest.mock import Mock, patch

import board as boards
import gallery
import releases
import steps
import video_queue

from ._support import NOW, QueueCase

UUID = "00000000-0000-4000-8000-000000000001"
DAY = "2026-12-26T15:00:00Z"


def video(job):
    return {
        "privacy": {"id": 1}, "state": {"id": 1}, "name": job["title"], "shortUUID": "s", "uuid": UUID,
        "channel": {"name": releases.desk.CHANNEL}, "language": {"id": "de"}, "publishedAt": DAY,
    }


class ReleaseTest(QueueCase):
    def test_a_film_goes_up_private_with_its_day(self):
        self.desk()
        self.digest()
        job = self.paper_job("a")
        sheet = releases.sheet(self.board, "a", NOW)
        self.assertEqual((sheet["fields"]["privacy"], sheet["moment"]), (3, DAY))
        releases.note_upload(self.board, "a", UUID, sheet["moment"])
        self.assertEqual((job["state"], job["date"]), ("scheduled", DAY))

    def test_one_film_a_day_and_never_in_the_past(self):
        self.desk(episodes={"x": {"published": "2026-12-26"}})
        self.assertEqual(releases.free_moment(self.board, False, NOW), "2026-12-27T15:00:00Z")
        self.paper_job("a", state="scheduled", date="2026-12-27T15:00:00Z")
        self.assertEqual(releases.free_moment(self.board, False, NOW), "2026-12-28T15:00:00Z")
        self.assertEqual(releases.free_moment(self.board, True, NOW), "2026-12-26T13:00:00Z")
        self.board["jobs"].clear()
        late = datetime.fromisoformat("2026-12-28T15:00:01+00:00").timestamp()
        self.assertEqual(releases.free_moment(self.board, False, late), "2026-12-29T15:00:00Z")
        close = datetime.fromisoformat("2026-12-28T14:57:00+00:00").timestamp()
        self.assertEqual(releases.free_moment(self.board, False, close), "2026-12-29T15:00:00Z")

    def test_an_open_condition_gives_no_date(self):
        self.desk()
        self.digest()
        job = self.paper_job("a", gates=[{"gate": "public", "text": "yes of the guest"}])
        self.assertNotIn("scheduleUpdate[updateAt]", releases.sheet(self.board, "a", NOW)["fields"])
        releases.note_upload(self.board, "a", UUID, "")
        releases.step(self.board, NOW)
        self.assertEqual((job["state"], job["date"]), ("uploaded-private", ""))
        with self.assertRaises(boards.Refused):
            video_queue.scheduled(self.board, "a", [""], NOW)
        boards.open_gate(self.board, "a", "yes of the guest", "letter")
        releases.step(self.board, NOW)
        self.assertTrue(any(line.startswith("SCHEDULE a") for line in steps.wanted(self.board, NOW)))

    def test_a_topical_film_gets_its_moment_after_the_upload(self):
        self.desk()
        self.digest()
        job = self.paper_job("a", topical=True)
        self.assertNotIn("scheduleUpdate[updateAt]", releases.sheet(self.board, "a", NOW)["fields"])
        releases.note_upload(self.board, "a", UUID, "")
        releases.step(self.board, NOW)
        self.assertEqual((job["state"], job["date"]), ("uploaded-private", "2026-12-26T13:00:00Z"))
        self.assertTrue(any(line.startswith("SCHEDULE a") for line in steps.wanted(self.board, NOW)))

    def test_no_upload_of_an_unchecked_changed_or_double_film(self):
        self.digest()
        cases = {
            "unchecked": {"state": "rendered"}, "changed": {"proof": {"sha256": "y"}}, "no yes": {"consent": " "},
            "gate": {"gates": [{"gate": "upload", "text": "wait"}]}, "number": {"title": "B | Folge 2"},
        }
        for name, facts in cases.items():
            with self.subTest(name):
                self.desk()
                self.board["jobs"].clear()
                self.paper_job("a", **facts)
                with self.assertRaises((boards.Refused, releases.desk.Refused)):
                    releases.sheet(self.board, "a", NOW)

    def test_a_private_film_holds_its_number(self):
        self.desk()
        self.digest()
        self.paper_job("a", state="scheduled", date=DAY)
        self.paper_job("b", title="B | Folge 1")
        with self.assertRaises(releases.desk.Refused):
            releases.sheet(self.board, "b", NOW)

    def test_public_is_noted_only_after_a_look(self):
        state = self.desk()
        job = self.paper_job("a", state="scheduled", date=DAY, uuid=UUID)
        after = datetime.fromisoformat(DAY).timestamp() + 60
        hidden = urllib.error.HTTPError("u", 403, "no", {}, None)
        self.addCleanup(hidden.close)
        with patch.object(releases.desk, "fetch", side_effect=hidden):
            releases.step(self.board, after)
            self.assertEqual((job["state"], self.board["lines"]), ("scheduled", []))
            releases.step(self.board, after + releases.LATE)
        self.assertEqual(len(self.board["lines"]), 1)
        with (
            patch.object(releases.desk, "fetch", return_value=video(job)),
            patch.object(releases.desk, "ready", side_effect=lambda state, name, file, consent: None),
        ):
            releases.step(self.board, after)
        self.assertEqual((job["state"], state["episodes"]["a"]["url"]), ("public", job["url"]))

    def test_the_list_of_the_desk_is_locked_while_a_public_film_is_written_into_it(self):
        state = self.desk()
        job = self.paper_job("a", state="scheduled", date=DAY, uuid=UUID)

        def noted(queue, name, url, day):
            with (self.home / "desk.lock").open("w") as other, self.assertRaises(BlockingIOError):
                fcntl.flock(other, fcntl.LOCK_EX | fcntl.LOCK_NB)
            queue["episodes"][name].update(url=url, published=day)

        with (
            patch.object(releases.desk, "fetch", return_value=video(job)),
            patch.object(releases.desk, "ready"),
            patch.object(releases.desk, "published", side_effect=noted) as published,
        ):
            releases.step(self.board, datetime.fromisoformat(DAY).timestamp() + 60)
        self.assertEqual((published.call_count, state["episodes"]["a"]["url"]), (1, job["url"]))

    def test_a_replacement_must_be_the_new_file(self):
        job = self.paper_job("a", replaces="https://video.veen.world/w/s")
        old = {**video(job), "duration": 60}
        with patch.object(releases.desk, "fetch", return_value=old), self.assertRaises(boards.Refused):
            releases.note_replacement(self.board, "a", job["replaces"], NOW)
        with patch.object(releases.desk, "fetch", return_value={**old, "inputFileUpdatedAt": "now"}):
            releases.note_replacement(self.board, "a", job["replaces"], NOW)
        self.assertEqual(job["state"], "public")


class StepTest(QueueCase):
    def test_a_step_comes_back_later_and_is_told_after_five_times(self):
        self.board["letters"]["l"] = {"topic": "l", "hours": 1, "delivered": 0, "answer": 0}
        self.assertIn("LETTER l", steps.offer(self.board, NOW))
        self.assertEqual(steps.offer(self.board, NOW + 60), steps.SILENT)
        for day in range(1, 6):
            steps.offer(self.board, NOW + day * 86400)
        self.assertEqual(len(self.board["lines"]), 1)
        self.board["letters"]["l"]["delivered"] = NOW
        self.assertEqual(steps.offer(self.board, NOW + 900000), steps.SILENT)
        self.assertEqual(self.board["offers"], {})

    def test_an_idle_queue_says_nothing(self):
        with patch.object(video_queue.pi_slot, "heavy_work", return_value=[]):
            self.assertEqual(video_queue.tick(self.home, NOW), [])

    def test_a_broken_part_does_not_stop_the_others(self):
        broken = Mock(side_effect=OSError("disk"))
        with patch.object(video_queue.letters, "step", broken), patch.object(video_queue.gallery, "step") as last:
            lines = video_queue.tick(self.home, NOW) + video_queue.tick(self.home, NOW + 300)
        self.assertEqual((len(lines), last.call_count), (1, 2))


class GalleryTest(QueueCase):
    def setUp(self):
        super().setUp()
        (self.home / "caption").write_text("Neu", encoding="utf-8")
        (self.home / "1.jpg").write_bytes(b"x")
        cards = [{"file": str(self.home / "1.jpg"), "alt": "card"}]
        self.film = self.job("a", state="public", url="https://v/w/s", cards=cards, caption=str(self.home / "caption"))
        self.api, self.client = Mock(), Mock()
        self.api.form_data.return_value = (b"", "kind")
        self.api.connect.return_value = self.client
        self.api.account_api.ApiError = self.api.LoginError = OSError
        self.client._send.return_value = {"id": "1"}
        self.client.recent.return_value = []
        self.client.post.return_value = {"url": "https://p/1", "visibility": "unlisted"}

    def step(self):
        with patch.object(gallery.importlib, "import_module", return_value=self.api):
            gallery.step(self.board)

    def test_a_public_film_gets_one_gallery(self):
        self.step()
        self.step()
        self.assertEqual(self.client.post.call_count, 1)
        self.assertEqual((self.film["gallery"], self.film["boost"]), ("https://p/1", "by hand"))

    def test_an_earlier_gallery_is_found_again(self):
        self.client.recent.return_value = [{"content": json.dumps(self.film["url"]), "url": "https://p/0", "visibility": "public"}]
        self.step()
        self.client.post.assert_not_called()
        self.assertEqual(self.film["gallery"], "https://p/0")


if __name__ == "__main__":
    unittest.main()
