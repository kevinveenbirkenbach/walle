import contextlib
import io
import json
import threading
import unittest
from pathlib import Path
from unittest.mock import Mock, patch

import films
import tube

from ._server import UUID, VIDEO, ServerCase

SOON = "2999-01-01T15:00:00Z"
URL = f"{films.ORIGIN}/w/{UUID}"
WHILE = 0.2
NEW = "New | Folge 1"
WAIT = [{"gate": "public", "text": "yes of the guest"}]


class TubeTest(ServerCase):
    def setUp(self):
        super().setUp()
        self.desk()
        self.digest()

    def ordered(self, **facts):
        job = self.paper_job("a", **facts)
        Path(job["output"]).write_bytes(b"0123456789")
        (self.home / "queue.json").write_text(json.dumps(self.board), encoding="utf-8")

    def noted(self):
        return json.loads((self.home / "queue.json").read_text(encoding="utf-8"))["jobs"]["a"]

    def test_an_upload_goes_on_and_is_noted(self):
        self.ordered()
        with patch.object(films, "PIECE", 4):
            with patch.object(tube, "SECONDS", 0):
                self.assertEqual(tube.upload(self.home, "a"), tube.AGAIN)
            self.assertEqual(self.noted()["state"], "verified")
            tube.upload(self.home, "a")
        self.assertEqual((self.server.got, self.server.count("POST", films.ORIGIN + films.START)), (b"0123456789", 1))
        self.assertEqual(self.server.count("PUT", f"{VIDEO}/captions/de"), 1)
        self.assertEqual((self.noted()["state"], self.noted()["uuid"]), ("scheduled", UUID))

    def rename(self):
        with tube.boards.opened(self.home) as board:
            tube.boards.change(board, self.home, "a", {"title": NEW})

    def renamed_while(self, name):
        def late(*args):
            other.start()
            other.join(WHILE)
            return real(*args)

        def refused():
            with contextlib.suppress(tube.boards.Refused):
                self.rename()

        other = threading.Thread(target=refused)
        self.addCleanup(other.join)
        real = getattr(films, name)
        return patch.object(films, name, side_effect=late)

    def test_a_title_changed_while_the_upload_begins_never_splits_the_film(self):
        self.ordered()
        with self.renamed_while("begin") as begun, patch.object(films, "PIECE", 4), patch.object(tube, "SECONDS", 0):
            self.assertEqual(tube.upload(self.home, "a"), tube.AGAIN)
        begun.assert_called_once()
        tube.upload(self.home, "a")
        self.assertEqual((self.noted()["state"], self.noted()["title"]), ("scheduled", self.server.video["name"]))

    def test_a_title_changed_during_the_sign_in_starts_no_upload(self):
        self.ordered()

        @contextlib.contextmanager
        def slow_sign_in():
            self.rename()
            with real() as ask:
                yield ask

        real = tube.access.signed_in
        with patch.object(tube.access, "signed_in", slow_sign_in), self.assertRaisesRegex(tube.boards.Refused, "changed"):
            tube.upload(self.home, "a")
        self.assertEqual(self.server.count("POST", films.ORIGIN + films.START), 0)
        self.server.video["name"] = NEW
        tube.upload(self.home, "a")
        self.assertEqual((self.noted()["state"], self.noted()["title"]), ("scheduled", NEW))

    def test_the_title_is_free_after_an_upload_that_could_not_begin(self):
        self.ordered()
        refused = patch.object(tube.access, "signed_in", side_effect=tube.access.core.LoginError("closed"))
        with refused, self.assertRaises(tube.access.core.LoginError):
            tube.upload(self.home, "a")
        self.rename()
        self.assertEqual(self.noted()["title"], NEW)

    def test_a_date_is_noted_only_when_peertube_took_it(self):
        self.ordered(state="uploaded-private", uuid=UUID, date=SOON)
        self.server.keeps_changes = False
        with self.assertRaises(films.Problem):
            tube.schedule(self.home, "a")
        self.assertEqual(self.noted()["state"], "uploaded-private")
        self.server.keeps_changes = True
        tube.schedule(self.home, "a")
        self.assertEqual(self.noted()["state"], "scheduled")

    def test_a_video_becomes_public_now(self):
        self.ordered(state="scheduled", uuid=UUID, date=SOON)
        tube.publish(self.home, "a")
        self.assertEqual(self.server.video["privacy"], {"id": films.PUBLIC})
        self.assertLess(self.noted()["date"], SOON)

    def test_a_closed_gate_stops_before_the_sign_in(self):
        cases = {
            tube.publish: {"state": "uploaded-private", "uuid": UUID}, tube.schedule: {"state": "uploaded-private", "date": SOON},
            tube.replace: {"replaces": URL},
        }
        for command, facts in cases.items():
            with self.subTest(command.__name__):
                self.board["jobs"].clear()
                self.ordered(gates=WAIT, **facts)
                with self.assertRaises(tube.boards.Refused):
                    command(self.home, "a")
        self.assertEqual(self.server.calls, [])

    def test_a_replacement_waits_for_the_conversion_and_is_sent_once(self):
        self.ordered(replaces=URL)
        self.server.video["state"] = {"id": 2}
        self.assertEqual(tube.replace(self.home, "a"), tube.CONVERTING)
        self.assertEqual((self.noted()["state"], self.server.video["description"]), ("verified", "text"))
        self.server.video["state"] = {"id": 1}
        public = {"privacy": {"id": 1}, "state": {"id": 1}, "duration": 60, "inputFileUpdatedAt": "now"}
        with patch.object(tube.releases.desk, "fetch", return_value=public):
            tube.replace(self.home, "a")
        self.assertEqual((self.server.got, self.server.count("POST", f"{VIDEO}/source/replace-resumable")), (b"0123456789", 1))
        self.assertEqual(self.noted()["state"], "public")

    def test_corrected_papers_need_a_video(self):
        self.ordered(state="public", url=URL)
        tube.papers(self.home, "a")
        self.assertEqual(self.server.video["description"], "text")
        self.board["jobs"].clear()
        self.ordered()
        with self.assertRaises(tube.boards.Refused):
            tube.papers(self.home, "a")

    def test_an_unexpected_fault_shows_no_detail(self):
        broken = Mock(side_effect=KeyError("hidden"))
        with (
            patch.dict(tube.COMMANDS, {"upload": broken}), patch.object(tube.signal, "signal"),
            contextlib.redirect_stderr(io.StringIO()) as told,
        ):
            self.assertEqual(tube.main(["upload", "a"]), 1)
        self.assertNotIn("hidden", told.getvalue())


if __name__ == "__main__":
    unittest.main()
